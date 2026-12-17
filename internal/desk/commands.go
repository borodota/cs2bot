package desk

import (
	"errors"
	"fmt"
	"slices"
	"strings"
	"time"
)

// Command is the only way for the GUI to change the ledger. Week is echoed
// back by time-sensitive forms so an open dialog cannot credit the next week.
type Command struct {
	ID       string `json:"id"`
	Name     string `json:"name"`
	Enabled  bool   `json:"enabled"`
	Position int    `json:"position"`
	XP       int    `json:"xp"`
	Ready    bool   `json:"ready"`
	Week     int64  `json:"week"`
	Both     bool   `json:"both"`
	Items    []Item `json:"items"`
	DropID   int64  `json:"dropID"`
	Amount   *int64 `json:"amount"`
	Confirm  bool   `json:"confirm"`
}

var (
	errMissing  = errors.New("Аккаунт не найден")
	errNoRun    = errors.New("Сначала запустите очередь")
	errCurrent  = errors.New("Сначала отложите текущий аккаунт или остановите очередь")
	errReceived = errors.New("Дроп уже отмечен на этой неделе")
	errBoundary = errors.New("Началась другая учётная неделя. Откройте форму заново и проверьте дату")
)

func (s *State) Rollover(now time.Time) bool {
	next := s.Settings.Period(now)
	if next == s.Week {
		return false
	}
	s.Week = next
	s.Run = Run{Mode: Idle}
	for i := range s.Accounts {
		s.Accounts[i].ReadyAt = 0
	}
	s.AddLog(now.Unix(), "info", "Обновлена учётная неделя. Проверьте опыт и запустите очередь заново")
	return true
}

func (s *State) Restore(now time.Time) bool {
	if s.Rollover(now) {
		return true
	}
	if s.Run.Mode != Running {
		return false
	}
	s.Pause(now.Unix(), "Очередь восстановлена после перезапуска. Нажмите «Продолжить»")
	return true
}

func (s *State) Pause(at int64, reason string) {
	if s.Run.Mode != Running {
		return
	}
	s.Run.Mode = Paused
	s.Run.Reason = reason
	s.AddLog(at, "warn", reason)
}

func (s *State) next(at int64) {
	for _, a := range s.Accounts {
		if a.Enabled && !slices.Contains(s.Run.Skipped, a.ID) && !s.Claimed(a.ID) {
			s.Run.Current = a.ID
			s.AddLog(at, "info", "Выбран аккаунт "+a.Name)
			return
		}
	}
	s.Run.Current = ""
	s.Run.Mode = Done
	s.Run.Reason = ""
	s.AddLog(at, "ok", fmt.Sprintf("Очередь пройдена. Отложено аккаунтов — %d", len(s.Run.Skipped)))
}

func (s *State) Import(at int64, profiles []Account) (int, error) {
	added := 0
	for _, profile := range profiles {
		if !ValidID(profile.ID) || s.Account(profile.ID) != nil {
			continue
		}
		name := strings.TrimSpace(profile.Name)
		if !CleanText(name, 64) {
			name = "Steam " + profile.ID[len(profile.ID)-5:]
		}
		s.Accounts = append(s.Accounts, Account{ID: profile.ID, Name: name, Enabled: true})
		added++
	}
	if len(s.Accounts) > MaxAccounts {
		return 0, fmt.Errorf("Поддерживается до %d аккаунтов", MaxAccounts)
	}
	if added > 0 {
		s.queueChanged()
	}
	s.AddLog(at, "info", fmt.Sprintf("Импорт из Steam завершён. Добавлено аккаунтов — %d", added))
	return added, nil
}

func (s *State) queueChanged() {
	if s.Run.Mode == Done {
		s.Run = Run{Mode: Idle}
	}
}

// Apply is called on a scratch copy. The store commits it only after Validate.
func (s *State) Apply(now time.Time, op string, c Command) error {
	at := now.Unix()
	a := s.Account(c.ID)
	switch op {
	case "start":
		switch s.Run.Mode {
		case Running:
			return errors.New("Очередь уже запущена")
		case Paused:
			s.Run.Mode = Running
			s.Run.Reason = ""
			s.AddLog(at, "info", "Очередь продолжена")
		default:
			if s.Summary(true).Enabled == 0 {
				return errors.New("Включите хотя бы один аккаунт")
			}
			s.Run = Run{Mode: Running}
			s.next(at)
		}
		return nil
	case "pause":
		if s.Run.Mode != Running {
			return errNoRun
		}
		s.Pause(at, "Пауза по запросу пользователя")
		return nil
	case "stop":
		s.Run = Run{Mode: Idle}
		s.AddLog(at, "info", "Очередь остановлена. История сохранена")
		return nil
	case "skip":
		if s.Run.Mode != Running || s.Run.Current != c.ID || a == nil {
			return errors.New("Отложить можно только текущий аккаунт в запущенной очереди")
		}
		s.Run.Skipped = append(s.Run.Skipped, a.ID)
		s.AddLog(at, "info", a.Name+" отложен до следующего запуска очереди")
		s.next(at)
		return nil
	case "add":
		if !ValidID(c.ID) {
			return errors.New("Введите SteamID64 личного профиля из 17 цифр")
		}
		if a != nil {
			return errors.New("Этот SteamID64 уже добавлен")
		}
		if len(s.Accounts) >= MaxAccounts {
			return errors.New("Достигнут лимит аккаунтов")
		}
		if !CleanText(c.Name, 64) {
			return errors.New("Укажите псевдоним от 1 до 64 символов")
		}
		s.Accounts = append(s.Accounts, Account{ID: c.ID, Name: c.Name, Enabled: true})
		s.queueChanged()
		s.AddLog(at, "info", "Добавлен аккаунт "+c.Name)
		return nil
	case "sale", "undo":
		return s.historyAction(at, op, c)
	}
	if a == nil {
		return errMissing
	}
	switch op {
	case "rename":
		if !CleanText(c.Name, 64) {
			return errors.New("Укажите псевдоним от 1 до 64 символов")
		}
		a.Name = c.Name
		s.AddLog(at, "info", "Новое имя профиля — "+a.Name)
	case "enable":
		if s.Run.Current == a.ID && !c.Enabled {
			return errCurrent
		}
		a.Enabled = c.Enabled
		s.queueChanged()
		action := " исключён из очереди"
		if c.Enabled {
			action = " включён в очередь"
		}
		s.AddLog(at, "info", a.Name+action)
	case "move":
		if c.Position < 0 || c.Position >= len(s.Accounts) {
			return errors.New("Номер позиции вне списка")
		}
		from := s.Index(c.ID)
		v := *a
		s.Accounts = slices.Delete(s.Accounts, from, from+1)
		s.Accounts = slices.Insert(s.Accounts, c.Position, v)
		s.AddLog(at, "info", fmt.Sprintf("%s перемещён на позицию %d", v.Name, c.Position+1))
	case "remove":
		if !c.Confirm {
			return errors.New("Подтвердите удаление аккаунта")
		}
		if s.Run.Current == a.ID {
			return errCurrent
		}
		i := s.Index(c.ID)
		s.AddLog(at, "info", "Аккаунт "+a.Name+" убран из списка. История сохранена")
		s.Accounts = slices.Delete(s.Accounts, i, i+1)
		s.Run.Skipped = slices.DeleteFunc(s.Run.Skipped, func(id string) bool { return id == c.ID })
		s.queueChanged()
	case "progress":
		if c.Week != s.Week {
			return errBoundary
		}
		if s.Claimed(c.ID) {
			return errReceived
		}
		if c.XP < 0 || c.XP > XPPerLevel {
			return errors.New("Опыт должен быть от 0 до 5 000 XP")
		}
		a.XP = c.XP
		a.Updated = at
		a.ReadyAt = 0
		if c.Ready {
			a.ReadyAt = at
		}
		s.AddLog(at, "info", fmt.Sprintf("%s · указано %d XP", a.Name, c.XP))
	case "claim", "mark":
		if c.Week != s.Week {
			return errBoundary
		}
		if !c.Confirm {
			return errors.New("Подтвердите, что награда уже получена в CS2")
		}
		if s.Claimed(c.ID) {
			return errReceived
		}
		if !validCount(len(c.Items), c.Both) || (op == "claim") != (len(c.Items) > 0) {
			return errors.New("Запишите два предмета либо один предмет за обе ячейки")
		}
		for _, item := range c.Items {
			if !CleanText(item.Name, 160) || !ValidMoney(item.Price) || item.Sold != nil || item.SoldAt != 0 {
				return errors.New("Проверьте название и цену каждого предмета")
			}
		}
		s.Sequence++
		s.History = append(s.History, Drop{ID: s.Sequence, At: at, Account: a.ID, Alias: a.Name, Both: c.Both, Items: slices.Clone(c.Items)})
		a.XP = 0
		a.Updated = 0
		a.ReadyAt = 0
		s.AddLog(at, "ok", a.Name+" · получение дропа подтверждено пользователем")
		s.Run.Skipped = slices.DeleteFunc(s.Run.Skipped, func(id string) bool { return id == c.ID })
		if s.Run.Current == a.ID {
			s.next(at)
		}
	default:
		return errors.New("Неизвестная команда")
	}
	return nil
}

func (s *State) historyAction(at int64, op string, c Command) error {
	i := slices.IndexFunc(s.History, func(h Drop) bool { return h.ID == c.DropID })
	if i < 0 {
		return errors.New("Запись не найдена")
	}
	h := &s.History[i]
	if op == "undo" {
		if !c.Confirm {
			return errors.New("Подтвердите удаление записи")
		}
		s.AddLog(at, "warn", "Отменена локальная запись о дропе для "+h.Alias)
		s.History = slices.Delete(s.History, i, i+1)
		s.queueChanged()
		return nil
	}
	if c.Position < 0 || c.Position >= len(h.Items) || !ValidMoney(c.Amount) {
		return errors.New("Проверьте выбранный предмет и сумму продажи")
	}
	p := &h.Items[c.Position]
	if c.Amount == nil {
		p.SoldAt = 0
		s.AddLog(at, "info", "Снята отметка о продаже «"+p.Name+"»")
	} else {
		if p.Sold == nil {
			p.SoldAt = at
		}
		s.AddLog(at, "ok", "Учтена продажа «"+p.Name+"»")
	}
	p.Sold = c.Amount
	return nil
}

// BestPair accepts all four visible options, or other complete sets of
// two to eight single-slot items. Equal prices preserve the display order.
func BestPair(options []Item) ([2]int, error) {
	var empty [2]int
	if len(options) < 2 || len(options) > 8 {
		return empty, errors.New("Для сравнения нужно от двух до восьми вариантов")
	}
	indices := make([]int, len(options))
	for i, p := range options {
		if !CleanText(p.Name, 160) || !ValidMoney(p.Price) || p.Price == nil {
			return empty, errors.New("Для рекомендации укажите все названия и цены")
		}
		indices[i] = i
	}
	slices.SortStableFunc(indices, func(a, b int) int {
		if *options[a].Price > *options[b].Price {
			return -1
		}
		if *options[a].Price < *options[b].Price {
			return 1
		}
		return 0
	})
	return [2]int{indices[0], indices[1]}, nil
}
