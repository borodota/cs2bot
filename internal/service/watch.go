package service

import (
	"github.com/borodota/cs2bot/internal/desk"
	"github.com/borodota/cs2bot/internal/integration"
	"github.com/borodota/cs2bot/internal/platform"
)

type tracker struct {
	id, phase                               string
	openedSteam                             bool
	launchAt, hangAt, missingAt, matchSince int64
	pid                                     uint32
}

type decision struct {
	phase, note string
	pause       bool
	launch      string
	alert       bool
}

// observe is entirely driven by sampled state and a clock. Receiving a GSI
// message never launches an application, marks a drop or awards experience.
func (t *tracker) observe(at int64, s desk.State, p platform.Processes, g integration.Telemetry) decision {
	if s.Run.Mode != desk.Running {
		*t = tracker{}
		return decision{}
	}
	if t.id != s.Run.Current {
		*t = tracker{id: s.Run.Current}
	}
	d := t.decide(at, s, p, g)
	if d.phase == t.phase && !d.pause && d.launch == "" {
		d.note = ""
		d.alert = false
	}
	t.phase = d.phase
	return d
}

func (t *tracker) decide(at int64, s desk.State, p platform.Processes, g integration.Telemetry) decision {
	if t.pid != 0 && p.GamePID != t.pid {
		if t.missingAt == 0 {
			t.missingAt = at
		}
		if at-t.missingAt >= 4 {
			return decision{phase: "lost", note: "CS2 закрыта или завершилась с ошибкой. Прогресс сохранён. Проверьте клиент и продолжите очередь", pause: true, alert: true}
		}
		return decision{phase: "check"}
	}
	t.missingAt = 0
	if !p.Steam {
		t.matchSince = 0
		if s.Settings.AutoLaunch && !t.openedSteam {
			t.openedSteam = true
			return decision{phase: "steam", launch: "steam", note: "Запрошен запуск Steam"}
		}
		return decision{phase: "steam", note: "Откройте Steam"}
	}
	if p.ID != t.id {
		t.matchSince = 0
		if p.GamePID != 0 {
			return decision{phase: "othergame", note: "Игра открыта под другим или неподтверждённым профилем. Закройте её и выберите нужный аккаунт"}
		}
		return decision{phase: "login", note: "Ожидается выбор профиля в Steam", alert: true}
	}
	if t.matchSince == 0 {
		t.matchSince = at
	}
	if p.GamePID == 0 {
		if t.launchAt > 0 {
			if at-t.launchAt >= 150 {
				return decision{phase: "timeout", note: "CS2 не появилась за 150 секунд. Проверьте загрузки Steam и продолжите очередь", pause: true, alert: true}
			}
			return decision{phase: "starting"}
		}
		if s.Settings.AutoLaunch && at-t.matchSince >= 3 {
			t.launchAt = at
			return decision{phase: "starting", launch: "game", note: "Активный SteamID совпадает. Запрошен запуск CS2"}
		}
		return decision{phase: "verified"}
	}
	t.pid = p.GamePID
	if p.Hung {
		if t.hangAt == 0 {
			t.hangAt = at
		}
		if at-t.hangAt >= 30 {
			return decision{phase: "hung", note: "Окно CS2 не отвечает 30 секунд. Проверьте игру. Процесс не завершён принудительно", pause: true, alert: true}
		}
		return decision{phase: "check"}
	}
	t.hangAt = 0
	if !g.Live(at) {
		return decision{phase: "waiting", note: "CS2 запущена. Нет свежих данных GSI, доступен ручной учёт"}
	}
	if g.ID != t.id {
		return decision{phase: "mismatch", note: "SteamID в данных игры отличается от текущего профиля. Ожидание синхронизации"}
	}
	if g.Menu() {
		return decision{phase: "menu", note: "Обнаружено меню CS2. Выберите «Бой насмерть» и начните поиск"}
	}
	if g.DM() && g.Map != "" {
		if g.Phase == "gameover" {
			return decision{phase: "over", note: "Матч DM окончен. Проверьте опыт и доступность набора в CS2", alert: true}
		}
		if g.Phase == "warmup" || g.Activity != "playing" {
			return decision{phase: "loaded", note: "Карта Deathmatch загружена. Ожидается участие игрока"}
		}
		return decision{phase: "dm", note: "Участие в Deathmatch подтверждено. Опыт проверяйте после завершения матча"}
	}
	if g.Map != "" {
		return decision{phase: "other", note: "Загружен другой режим игры"}
	}
	return decision{phase: "loading"}
}
