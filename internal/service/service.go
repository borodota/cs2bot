// Package service serializes ledger mutations, samples the OS and connects
// optional services. A failed write never advances the in-memory queue.
package service

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
	"sync"
	"time"

	"github.com/borodota/cs2bot/internal/desk"
	"github.com/borodota/cs2bot/internal/integration"
	"github.com/borodota/cs2bot/internal/platform"
	"github.com/borodota/cs2bot/internal/practice"
)

type live struct {
	platform.Processes
	Phase      string                `json:"phase"`
	GSI        bool                  `json:"gsi"`
	Listening  bool                  `json:"listening"`
	Telemetry  integration.Telemetry `json:"telemetry"`
	SteamDir   string                `json:"steamDir"`
	GameDir    string                `json:"gameDir"`
	Bots       int                   `json:"bots"`
	Difficulty int                   `json:"difficulty"`
	Warning    string                `json:"warning"`
}

type Snapshot struct {
	Play Play `json:"play"`
	desk.State
	Live     live         `json:"live"`
	Weekly   desk.Summary `json:"weekly"`
	Total    desk.Summary `json:"total"`
	HasToken bool         `json:"hasToken"`
	Demo     bool         `json:"demo"`
}

type saved interface{ Save(desk.Record) error }

type Service struct {
	play      Play
	mu        sync.Mutex
	ctx       context.Context
	cancel    context.CancelFunc
	wg        sync.WaitGroup
	now       func() time.Time
	demo      bool
	host      platform.Host
	db        saved
	record    desk.Record
	live      live
	track     tracker
	directory *integration.Directory
	market    *integration.Market
	receiver  *integration.Receiver
	messages  chan string
}

func New(disk *desk.Disk, host platform.Host) (*Service, error) {
	r, err := disk.Load(time.Now())
	if err != nil {
		return nil, err
	}
	ctx, cancel := context.WithCancel(context.Background())
	s := &Service{host: host, db: disk, ctx: ctx, cancel: cancel, record: r, now: time.Now,
		directory: integration.NewDirectory(), market: integration.NewMarket(), receiver: integration.NewReceiver(r.GSIKey), messages: make(chan string, 32)}
	s.discover()
	if err = s.receiver.Listen(ctx); err != nil {
		s.log("warn", err.Error())
	} else {
		s.live.Listening = true
	}
	s.live.Processes, _ = host.Processes()
	s.wg.Add(2)
	go s.monitor()
	go s.messenger()
	return s, nil
}

func (s *Service) Close() {
	if s.cancel != nil {
		s.cancel()
		s.wg.Wait()
	}
}

func (s *Service) discover() {
	cfg := s.record.State.Settings
	steam := cfg.SteamDir
	if steam == "" {
		steam = s.host.SteamDir()
	}
	root := cfg.GameDir
	if root == "" {
		root = integration.FindGame(steam)
	}
	s.live.SteamDir = steam
	s.live.GameDir = root
	dir := integration.CSGODir(root)
	s.live.Bots, s.live.Difficulty = practice.Status(dir)
	s.live.GSI = s.receiver.Installed(dir)
}

func (s *Service) snapshotLocked() Snapshot {
	st := s.record.State.Clone()
	l := s.live
	if s.receiver != nil {
		t := s.receiver.Last()
		if t.Live(s.now().Unix()) && l.GamePID != 0 {
			l.Telemetry = t
		}
	}
	return Snapshot{Play: s.play, State: st, Live: l, Weekly: st.Summary(true), Total: st.Summary(false), HasToken: s.record.TelegramCipher != "", Demo: s.demo}
}

func (s *Service) Snapshot() Snapshot {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.snapshotLocked()
}

func (s *Service) commit(change func(*desk.Record) error) error {
	r := s.record
	r.State = r.State.Clone()
	if err := change(&r); err != nil {
		return err
	}
	if err := r.State.Validate(); err != nil {
		return err
	}
	if s.db != nil {
		if err := s.db.Save(r); err != nil {
			s.live.Warning = "Ошибка записи. " + err.Error()
			// Do not continue external actions when persistence is unavailable.
			s.record.State.Pause(s.now().Unix(), "Сбой сохранения. Проверьте свободное место и права на папку данных")
			return err
		}
	}
	s.record = r
	s.live.Warning = ""
	return nil
}
func (s *Service) log(kind, msg string) {
	_ = s.commit(func(r *desk.Record) error { r.State.AddLog(s.now().Unix(), kind, msg); return nil })
}

func (s *Service) Journal(kind, msg string) { s.mu.Lock(); defer s.mu.Unlock(); s.log(kind, msg) }
func (s *Service) advanceWeek() error {
	now := s.now()
	if s.record.State.Week == s.record.State.Settings.Period(now) {
		return nil
	}
	s.track = tracker{}
	s.live.Phase = ""
	return s.commit(func(r *desk.Record) error { r.State.Rollover(now); return nil })
}

func (s *Service) monitor() {
	defer s.wg.Done()
	timer := time.NewTicker(2 * time.Second)
	defer timer.Stop()
	for {
		select {
		case <-s.ctx.Done():
			return
		case <-timer.C:
			p, err := s.host.Processes()
			s.mu.Lock()
			if err != nil {
				s.live.Warning = "Windows не предоставила список процессов. Ожидание повторной проверки"
			} else {
				s.sample(s.now().Unix(), p, s.receiver.Last())
			}
			s.mu.Unlock()
		}
	}
}

func (s *Service) sample(at int64, p platform.Processes, g integration.Telemetry) {
	if s.advanceWeek() != nil {
		return
	}
	if s.live.GamePID != 0 && s.live.GamePID != p.GamePID {
		s.receiver.Reset()
		g = integration.Telemetry{}
	}
	s.live.Processes = p
	s.watchPlay(at, p, g)
	st := s.record.State
	d := s.track.observe(at, st, p, g)
	s.live.Phase = d.phase
	if d.note == "" {
		return
	}
	alias := ""
	if a := st.Account(st.Run.Current); a != nil {
		alias = a.Name + " · "
	}
	err := s.commit(func(r *desk.Record) error {
		if d.pause {
			r.State.Pause(at, d.note)
		} else {
			r.State.AddLog(at, "info", alias+d.note)
		}
		return nil
	})
	if err != nil {
		return
	}
	if d.alert {
		s.enqueue(alias + d.note)
	}
	if d.launch != "" {
		if err := s.queueLaunch(d.launch == "game", st.Run.Current); err != nil {
			_ = s.commit(func(r *desk.Record) error { r.State.Pause(at, err.Error()); return nil })
			s.enqueue("Не удалось запустить клиент. Проверьте журнал DropDesk")
		}
	}
}

// Queue runs can request the official preference only. No public address or
// practice commands are carried over from a previous single-account launch.
func (s *Service) queueLaunch(game bool, id string) error {
	if !game {
		return s.host.OpenSteam(false)
	}
	client, ok := s.host.(launcher)
	if !ok {
		return errors.New("Запуск CS2 доступен в Windows")
	}
	return client.StartOnline(integration.Destination{Kind: integration.Official}, id)
}

func (s *Service) enqueue(note string) {
	if s.demo || !s.record.State.Settings.Telegram {
		return
	}
	select {
	case s.messages <- note:
	default:
		s.log("warn", "Очередь Telegram заполнена. Уведомление пропущено")
	}
}
func (s *Service) send(note string) error {
	s.mu.Lock()
	cipher, settings := s.record.TelegramCipher, s.record.State.Settings
	s.mu.Unlock()
	if cipher == "" || settings.ChatID == "" {
		return errors.New("Сохраните токен и Chat ID")
	}
	secret, err := s.host.Unprotect(cipher)
	if err != nil {
		return err
	}
	return integration.Notify(s.ctx, secret, settings.ChatID, "DropDesk · "+note)
}
func (s *Service) messenger() {
	defer s.wg.Done()
	for {
		select {
		case <-s.ctx.Done():
			return
		case msg := <-s.messages:
			s.mu.Lock()
			enabled := s.record.State.Settings.Telegram
			s.mu.Unlock()
			if !enabled {
				continue
			}
			if err := s.send(msg); err != nil && s.ctx.Err() == nil {
				s.Journal("error", err.Error())
			}
			select {
			case <-s.ctx.Done():
				return
			case <-time.After(1100 * time.Millisecond):
			}
		}
	}
}

type Preferences struct {
	Settings desk.Settings `json:"settings"`
	Token    string        `json:"token"`
	Forget   bool          `json:"forget"`
}

func (s *Service) settings(pref Preferences) error {
	cfg := pref.Settings
	if s.play.Active() && (cfg.GameDir != s.record.State.Settings.GameDir || cfg.SteamDir != s.record.State.Settings.SteamDir) {
		return errors.New("Сначала завершите отслеживание запуска DM")
	}
	if err := cfg.Validate(); err != nil {
		return err
	}
	if s.demo && (cfg.Telegram || pref.Token != "" || cfg.SteamDir != "" || cfg.GameDir != "") {
		return errDemo
	}
	if cfg.SteamDir != "" && !integration.LocalRoot(cfg.SteamDir) {
		return errors.New("Укажите локальный путь к Steam")
	}
	if cfg.GameDir != "" && !integration.IsGame(cfg.GameDir) {
		return errors.New("Укажите корневой каталог CS2 с папкой game")
	}
	if s.record.State.Run.Mode == desk.Running {
		return errors.New("Поставьте очередь на паузу для изменения настроек")
	}
	if err := s.commit(func(r *desk.Record) error {
		if pref.Forget {
			r.TelegramCipher = ""
		} else if pref.Token != "" {
			if !integration.ValidToken(pref.Token) {
				return errors.New("Проверьте формат токена Telegram")
			}
			cipher, err := s.host.Protect(pref.Token)
			if err != nil {
				return err
			}
			r.TelegramCipher = cipher
		}
		if cfg.Telegram && r.TelegramCipher == "" {
			return errors.New("Сохраните токен Telegram либо отключите уведомления")
		}
		r.State.Settings = cfg
		r.State.Rollover(s.now())
		r.State.AddLog(s.now().Unix(), "info", "Настройки сохранены")
		return nil
	}); err != nil {
		return err
	}
	if !s.demo {
		s.discover()
	}
	return nil
}

func (s *Service) action(op string, c desk.Command) error {
	if err := s.advanceWeek(); err != nil {
		return err
	}
	now := s.now()
	prev := s.record.State
	active := prev.Run.Mode == desk.Running && prev.Run.Current == c.ID
	if err := s.commit(func(r *desk.Record) error { return r.State.Apply(now, op, c) }); err != nil {
		return err
	}
	st := s.record.State
	if st.Run.Mode != desk.Running || st.Run.Current != prev.Run.Current || op == "start" {
		s.track = tracker{}
		s.live.Phase = ""
	}
	if op == "mark" || op == "claim" {
		h := st.History[len(st.History)-1]
		note := h.Alias + " · дроп отмечен"
		for _, item := range h.Items {
			note += "\n" + item.Name
			if item.Price != nil {
				note += fmt.Sprintf(" — %d,%02d ₽", *item.Price/100, *item.Price%100)
			}
		}
		s.enqueue(note)
		if !s.demo && op == "claim" && active && prev.Settings.AutoClose {
			s.requestClose(c.ID)
		}
	}
	if st.Run.Mode == desk.Done && prev.Run.Mode != desk.Done {
		s.enqueue("Очередь пройдена")
	}
	return nil
}

func (s *Service) requestClose(id string) {
	p, err := s.host.Processes()
	g := s.receiver.Last()
	if err != nil || p.ID != id || p.GamePID == 0 || p.GamePID != s.live.GamePID || p.Hung || !g.Live(s.now().Unix()) || g.ID != id || !g.Menu() {
		s.log("warn", "Автозакрытие пропущено. Требуется подтверждённое меню нужного профиля")
		return
	}
	if err = s.host.CloseGame(p.GamePID, s.live.GameDir); err != nil {
		s.log("warn", err.Error())
	} else {
		s.log("info", "CS2 запрошено штатное закрытие окна")
	}
}

var errDemo = errors.New("В деморежиме внешние операции отключены")

// Call returns data or a sanitized error. Never log the JSON request because
// settings can include a freshly entered Telegram token.
func (s *Service) Call(op, body string) (string, error) {
	if len(body) > 32768 {
		return "", errors.New("Слишком большой запрос")
	}
	var cmd desk.Command
	decode := func(v any) error {
		if json.Unmarshal([]byte(body), v) != nil {
			return errors.New("Проверьте введённые данные")
		}
		return nil
	}
	encode := func(v any) (string, error) { b, e := json.Marshal(v); return string(b), e }
	if op == "servers" {
		if s.demo {
			return "", errDemo
		}
		servers, err := s.directory.Servers(s.ctx)
		if err != nil {
			return "", err
		}
		return encode(servers)
	}
	if op == "quote" || op == "rank" {
		if err := decode(&cmd); err != nil {
			return "", err
		}
		if op == "rank" {
			pair, err := desk.BestPair(cmd.Items)
			if err != nil {
				return "", err
			}
			return encode(pair)
		}
		if s.demo {
			return "", errDemo
		}
		q, err := s.market.Lookup(s.ctx, cmd.Name)
		if err != nil {
			s.Journal("warn", err.Error())
			return "", err
		}
		return encode(q)
	}
	if op == "telegramTest" {
		if s.demo {
			return "", errDemo
		}
		err := s.send("Проверка уведомлений")
		if err != nil {
			s.Journal("error", err.Error())
			return "", err
		}
		s.Journal("ok", "Тестовое сообщение Telegram отправлено")
		return "true", nil
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if err := s.advanceWeek(); err != nil {
		return "", err
	}
	switch op {
	case "profiles":
		if s.demo {
			return "", errDemo
		}
		profiles, err := integration.Profiles(s.live.SteamDir)
		if err != nil {
			return "", err
		}
		return encode(profiles)
	case "play":
		var request PlayRequest
		if e := decode(&request); e != nil {
			return "", e
		}
		if err := s.beginPlay(request); err != nil {
			s.log("warn", err.Error())
			return "", err
		}
	case "cancelPlay":
		if s.play.ID != "" {
			s.log("info", "Отслеживание отдельного запуска остановлено. Приложения остаются открыты")
		}
		s.play = Play{}
	case "snapshot":
		return encode(s.snapshotLocked())
	case "settings":
		var pref Preferences
		if err := decode(&pref); err != nil {
			return "", err
		}
		if err := s.settings(pref); err != nil {
			return "", err
		}
	case "import", "scan", "gsiInstall", "gsiRemove", "openSteam", "openGame":
		if s.demo {
			return "", errDemo
		}
		if err := s.external(op); err != nil {
			s.log("error", err.Error())
			return "", err
		}
	default:
		if err := decode(&cmd); err != nil {
			return "", err
		}
		cmd.ID = strings.TrimSpace(cmd.ID)
		cmd.Name = strings.TrimSpace(cmd.Name)
		if s.play.Active() && (op == "start" || op == "remove" && cmd.ID == s.play.ID) {
			return "", errors.New("Сначала завершите отслеживание запуска DM")
		}
		if err := s.action(op, cmd); err != nil {
			return "", err
		}
	}
	return encode(s.snapshotLocked())
}

func (s *Service) external(op string) error {
	switch op {
	case "import":
		profiles, err := integration.Profiles(s.live.SteamDir)
		if err != nil {
			return err
		}
		return s.commit(func(r *desk.Record) error { _, e := r.State.Import(s.now().Unix(), profiles); return e })
	case "scan":
		s.discover()
		return nil
	case "gsiInstall", "gsiRemove":
		if s.play.Active() {
			return errors.New("Сначала завершите отслеживание запуска DM")
		}
		if !s.live.Listening && op == "gsiInstall" {
			return errors.New("Порт GSI не открыт. Освободите 37831 и перезапустите DropDesk")
		}
		if err := s.receiver.Install(integration.CSGODir(s.live.GameDir), op == "gsiRemove"); err != nil {
			return err
		}
		s.discover()
		s.log("ok", "Конфигурация GSI обновлена. Перезапустите игру")
		return nil
	case "openGame", "openSteam":
		if op == "openGame" {
			if s.play.Active() {
				return errors.New("Идёт отдельный запуск DM")
			}
			p, e := s.host.Processes()
			if e != nil || p.GamePID != 0 || p.ID == "" || p.ID != s.record.State.Run.Current || s.record.State.Run.Mode != desk.Running {
				return errors.New("Запустите очередь и выберите нужный профиль. CS2 не должна быть уже открыта")
			}
			s.track.id = p.ID
			s.track.launchAt = s.now().Unix()
		} else {
			s.track.openedSteam = true
		}
		if err := s.queueLaunch(op == "openGame", s.record.State.Run.Current); err != nil {
			return err
		}
		s.log("info", "Запрос запуска передан Steam")
	}
	return nil
}
