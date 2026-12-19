// Package desk owns the local ledger. All timestamps are Unix seconds and
// monetary values are kopecks. A nil price is distinct from a known zero.
package desk

import (
	"errors"
	"fmt"
	"slices"
	"strconv"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"
)

const (
	Schema             = 1
	XPPerLevel         = 5000
	MaxPrice    int64  = 100_000_000_00
	SteamBase   uint64 = 76561197960265728
	MaxAccounts        = 1000
	MaxLog             = 600
)

const (
	Idle    = "idle"
	Running = "running"
	Paused  = "paused"
	Done    = "done"
)

type Settings struct {
	Weekday    int    `json:"weekday"` // 0 is Sunday
	HourUTC    int    `json:"hourUTC"`
	AutoLaunch bool   `json:"autoLaunch"`
	AutoClose  bool   `json:"autoClose"`
	SteamDir   string `json:"steamDir"`
	GameDir    string `json:"gameDir"`
	Telegram   bool   `json:"telegram"`
	ChatID     string `json:"chatID"`
}

type Account struct {
	ID      string `json:"id"`
	Name    string `json:"name"`
	Enabled bool   `json:"enabled"`
	XP      int    `json:"xp"`
	Updated int64  `json:"updated"`
	ReadyAt int64  `json:"readyAt"`
}

type Run struct {
	Mode    string   `json:"mode"`
	Current string   `json:"current"`
	Skipped []string `json:"skipped"`
	Reason  string   `json:"reason"`
}

type Item struct {
	Name   string `json:"name"`
	Price  *int64 `json:"price"`
	Sold   *int64 `json:"sold"`
	SoldAt int64  `json:"soldAt"`
}

type Drop struct {
	ID      int64  `json:"id"`
	At      int64  `json:"at"`
	Account string `json:"account"`
	Alias   string `json:"alias"`
	Both    bool   `json:"both"`  // one special reward consumes two slots
	Items   []Item `json:"items"` // empty for an explicit "already received" marker
}

type Entry struct {
	At   int64  `json:"at"`
	Kind string `json:"kind"`
	Text string `json:"text"`
}

type State struct {
	Version  int       `json:"version"`
	Sequence int64     `json:"sequence"`
	Week     int64     `json:"week"`
	Settings Settings  `json:"settings"`
	Accounts []Account `json:"accounts"`
	Run      Run       `json:"run"`
	History  []Drop    `json:"history"`
	Log      []Entry   `json:"log"`
}

type Summary struct {
	Enabled   int   `json:"enabled"`
	Finished  int   `json:"finished"`
	Pending   int   `json:"pending"`
	Drops     int   `json:"drops"`
	Items     int   `json:"items"`
	Unknown   int   `json:"unknown"`
	Estimate  int64 `json:"estimate"`
	SoldCount int   `json:"soldCount"`
	Revenue   int64 `json:"revenue"`
}

func New(now time.Time) State {
	s := State{Version: Schema, Settings: Settings{Weekday: 3, HourUTC: 1, AutoLaunch: true}, Run: Run{Mode: Idle}}
	s.Week = s.Settings.Period(now)
	return s
}

func (cfg Settings) Period(now time.Time) int64 {
	utc := now.UTC()
	d := (int(utc.Weekday()) - cfg.Weekday + 7) % 7
	start := time.Date(utc.Year(), utc.Month(), utc.Day()-d, cfg.HourUTC, 0, 0, 0, time.UTC)
	if start.After(utc) {
		start = start.AddDate(0, 0, -7)
	}
	return start.Unix()
}

const WeekSeconds = 7 * 24 * 60 * 60

func (s State) InWeek(at int64) bool { return at >= s.Week && at < s.Week+WeekSeconds }
func (s State) Claimed(id string) bool {
	for i := len(s.History) - 1; i >= 0; i-- {
		h := s.History[i]
		if h.Account == id && s.InWeek(h.At) {
			return true
		}
	}
	return false
}

// Sales are counted by the date of the sale, not of the drop.
func (s State) Summary(weekly bool) Summary {
	var stats Summary
	for _, a := range s.Accounts {
		if a.Enabled {
			stats.Enabled++
			if s.Claimed(a.ID) {
				stats.Finished++
			} else if !slices.Contains(s.Run.Skipped, a.ID) {
				stats.Pending++
			}
		}
	}
	for _, h := range s.History {
		include := !weekly || s.InWeek(h.At)
		if include {
			stats.Drops++
		}
		for _, p := range h.Items {
			if include {
				stats.Items++
				if p.Price != nil {
					stats.Estimate += *p.Price
				} else {
					stats.Unknown++
				}
			}
			if p.Sold != nil && (!weekly || s.InWeek(p.SoldAt)) {
				stats.SoldCount++
				stats.Revenue += *p.Sold
			}
		}
	}
	return stats
}

// Clone allows a mutation to be rolled back if the disk write fails. Money
// pointers are immutable. Replacing a value always assigns a new pointer.
func (s State) Clone() State {
	s.Accounts = slices.Clone(s.Accounts)
	s.Run.Skipped = slices.Clone(s.Run.Skipped)
	s.History = slices.Clone(s.History)
	for i := range s.History {
		s.History[i].Items = slices.Clone(s.History[i].Items)
	}
	s.Log = slices.Clone(s.Log)
	return s
}

func (s *State) AddLog(at int64, kind, msg string) {
	s.Log = append(s.Log, Entry{at, kind, msg})
	if len(s.Log) > MaxLog {
		s.Log = s.Log[len(s.Log)-MaxLog:]
	}
}

func (s *State) Account(id string) *Account {
	for i := range s.Accounts {
		if s.Accounts[i].ID == id {
			return &s.Accounts[i]
		}
	}
	return nil
}

func (s State) Index(id string) int {
	return slices.IndexFunc(s.Accounts, func(a Account) bool { return a.ID == id })
}

func ValidID(id string) bool {
	n, err := strconv.ParseUint(id, 10, 64)
	return len(id) == 17 && err == nil && n > SteamBase && n <= SteamBase+4294967295
}

func CleanText(value string, limit int) bool {
	return value != "" && strings.TrimSpace(value) == value && utf8.ValidString(value) && utf8.RuneCountInString(value) <= limit &&
		!strings.ContainsFunc(value, func(r rune) bool {
			return unicode.IsControl(r) || r >= 0x202a && r <= 0x202e || r >= 0x2066 && r <= 0x2069
		})
}

func ValidMoney(p *int64) bool { return p == nil || (*p >= 0 && *p <= MaxPrice) }

func (cfg Settings) Validate() error {
	if cfg.Weekday < 0 || cfg.Weekday > 6 || cfg.HourUTC < 0 || cfg.HourUTC > 23 {
		return errors.New("Проверьте день и час начала недели (UTC)")
	}
	if cfg.ChatID != "" {
		id, err := strconv.ParseInt(cfg.ChatID, 10, 64)
		if err != nil || id == 0 || strconv.FormatInt(id, 10) != cfg.ChatID {
			return errors.New("Нужен числовой Chat ID Telegram")
		}
	}
	if cfg.Telegram && cfg.ChatID == "" {
		return errors.New("Введите Chat ID для уведомлений")
	}
	for _, p := range []string{cfg.SteamDir, cfg.GameDir} {
		if p != "" && !CleanText(p, 1024) {
			return errors.New("Некорректный путь к папке")
		}
	}
	return nil
}

func (s State) Validate() error {
	if s.Version != Schema {
		return fmt.Errorf("Неподдерживаемая версия данных %d", s.Version)
	}
	if err := s.Settings.Validate(); err != nil {
		return err
	}
	if s.Week <= 0 || s.Settings.Period(time.Unix(s.Week, 0)) != s.Week {
		return errors.New("Некорректное начало недели")
	}
	if len(s.Accounts) > MaxAccounts {
		return errors.New("Превышено число аккаунтов")
	}
	seen := map[string]bool{}
	for _, a := range s.Accounts {
		if !ValidID(a.ID) || seen[a.ID] || !CleanText(a.Name, 64) || a.XP < 0 || a.XP > XPPerLevel || a.Updated < 0 || a.ReadyAt < 0 {
			return errors.New("Проверьте данные аккаунтов и уникальность SteamID64")
		}
		seen[a.ID] = true
	}
	switch s.Run.Mode {
	case Running, Paused:
		a := s.Account(s.Run.Current)
		if a == nil || !a.Enabled || s.Claimed(a.ID) || slices.Contains(s.Run.Skipped, a.ID) {
			return errors.New("Состояние очереди не совпадает с текущим аккаунтом")
		}
	case Idle, Done:
		if s.Run.Current != "" {
			return errors.New("У завершённой очереди остался активный профиль")
		}
	default:
		return errors.New("Неизвестный режим очереди")
	}
	var previous int64
	for _, h := range s.History {
		if h.ID <= previous || h.ID > s.Sequence || h.At <= 0 || !CleanText(h.Alias, 64) || !ValidID(h.Account) || !validCount(len(h.Items), h.Both) {
			return errors.New("Повреждена запись истории")
		}
		previous = h.ID
		for _, p := range h.Items {
			if !CleanText(p.Name, 160) || !ValidMoney(p.Price) || !ValidMoney(p.Sold) || (p.Sold != nil) != (p.SoldAt > 0) {
				return errors.New("Некорректное название или сумма в истории")
			}
		}
	}
	return nil
}

func validCount(n int, both bool) bool { return (both && n == 1) || (!both && (n == 2 || n == 0)) }
