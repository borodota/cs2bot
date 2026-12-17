package service

import (
	"errors"
	"fmt"

	"github.com/borodota/cs2bot/internal/desk"
	"github.com/borodota/cs2bot/internal/integration"
	"github.com/borodota/cs2bot/internal/platform"
	"github.com/borodota/cs2bot/internal/practice"
)

type launcher interface {
	StartSteamFor(string) error
	StartPractice(practice.Options, string) error
}

type PlayRequest struct {
	ID      string           `json:"id"`
	Options practice.Options `json:"options"`
	GSI     bool             `json:"gsi"`
	Hint    bool             `json:"hint"`
}
type Play struct {
	PlayRequest
	Phase                                   string `json:"phase"`
	Note                                    string `json:"note"`
	Started                                 int64  `json:"started"`
	verifiedAt, launchAt, missingAt, hungAt int64
	pid                                     uint32
}

func (p Play) active() bool { return p.ID != "" && p.Phase != "error" && p.Phase != "ended" }

func (s *Service) beginPlay(c PlayRequest) error {
	if s.demo {
		return errDemo
	}
	if s.play.active() {
		return errors.New("Уже есть активный запуск. Сначала отмените его")
	}
	if s.record.State.Run.Mode == desk.Running {
		return errors.New("Сначала поставьте очередь на паузу")
	}
	a := s.record.State.Account(c.ID)
	if a == nil || !c.Options.Valid() {
		return errors.New("Выберите аккаунт, карту, число ботов и сложность")
	}
	obs, err := s.host.Processes()
	if err != nil {
		return errors.New("Не удалось проверить процессы Steam и CS2")
	}
	if obs.GamePID != 0 {
		return errors.New("CS2 уже открыта. Закройте её перед запуском локального матча")
	}
	app, ok := s.host.(launcher)
	if !ok {
		return errors.New("Запуск доступен только на Windows")
	}
	s.discover()
	dir := integration.CSGODir(s.live.GameDir)
	if dir == "" {
		return errors.New("В настройках укажите папку Counter-Strike Global Offensive, содержащую game")
	}
	if err = c.Options.Apply(dir, false); err != nil {
		return err
	}
	s.live.Bots, s.live.Difficulty = practice.Status(dir)
	if c.GSI {
		if !s.live.Listening {
			return errors.New("Порт GSI занят. Отключите отслеживание или освободите порт 37831")
		}
		if err = s.receiver.Install(dir, false); err != nil {
			return err
		}
		s.live.GSI = true
	}
	s.receiver.Reset()
	if !obs.Steam || obs.ID != c.ID {
		if !obs.Steam && c.Hint {
			err = app.StartSteamFor(c.ID)
		} else {
			err = s.host.OpenSteam(false)
		}
		if err != nil {
			return err
		}
	}
	now := s.now().Unix()
	s.play = Play{PlayRequest: c, Started: now}
	s.live.Processes = obs
	s.log("info", fmt.Sprintf("%s · локальная тренировка %s, ботов — %d", a.Name, c.Options.Map, c.Options.Bots))
	s.watchPlay(now, obs, integration.Telemetry{})
	return nil
}

func (s *Service) playStage(phase, note string) {
	if s.play.Phase == phase && s.play.Note == note {
		return
	}
	s.play.Phase = phase
	s.play.Note = note
	kind := "info"
	if phase == "error" {
		kind = "error"
		s.enqueue(note)
	}
	if phase == "dm" {
		kind = "ok"
	}
	s.log(kind, note)
}

// This one-profile launch is independent from weekly accounting. It never
// runs again on restart, never changes registry preferences, and never
// infers a successful join from just an existing process.
func (s *Service) watchPlay(at int64, p platform.Processes, g integration.Telemetry) {
	x := &s.play
	if !x.active() {
		return
	}
	stage := s.playStage
	if x.pid != 0 && p.GamePID != x.pid {
		if x.missingAt == 0 {
			x.missingAt = at
		}
		if at-x.missingAt >= 4 {
			stage("ended", "Процесс CS2 завершён. Можно снова нажать «Играть»")
		}
		return
	}
	x.missingAt = 0
	if x.launchAt == 0 {
		if at-x.Started >= 600 {
			stage("error", "Истекли 10 минут ожидания входа. Выберите аккаунт и повторите запуск")
			return
		}
		if p.GamePID != 0 {
			stage("error", "CS2 запущена вне этого сеанса. Автоматический запуск отменён")
			return
		}
		if !p.Steam || p.ID != x.ID {
			x.verifiedAt = 0
			if !p.Steam {
				stage("steam", "Открываем Steam. Если клиент покажет окно входа, войдите в нём")
			} else {
				stage("login", "В Steam выберите нужный профиль через «Сменить аккаунт». При запросе подтвердите Steam Guard. После входа игра запустится сама")
			}
			return
		}
		if x.verifiedAt == 0 {
			x.verifiedAt = at
		}
		if at-x.verifiedAt < 3 {
			stage("verify", "Профиль совпадает. Повторно проверяем SteamID перед запуском")
			return
		}
		if s.ctx != nil && s.ctx.Err() != nil {
			return
		}
		client, ok := s.host.(launcher)
		if !ok {
			stage("error", "Нет подключения к Windows")
			return
		}
		err := client.StartPractice(x.Options, x.ID)
		if err != nil {
			stage("error", err.Error())
			return
		}
		x.launchAt = at
		stage("start", "Steam получил запрос на запуск локального DM. Ожидаем CS2")
		return
	}
	if p.GamePID == 0 {
		if at-x.launchAt >= 150 {
			stage("error", "CS2 не запустилась за 150 секунд. Проверьте обновления Steam")
		}
		return
	}
	x.pid = p.GamePID
	if p.Hung {
		if x.hungAt == 0 {
			x.hungAt = at
		}
		if at-x.hungAt >= 30 {
			stage("error", "CS2 не отвечает 30 секунд. Проверьте игру и при необходимости перезапустите её")
		}
		return
	}
	x.hungAt = 0
	if p.ID != x.ID || g.Live(at) && g.ID != x.ID {
		stage("mismatch", "Активный профиль отличается от выбранного. Проверьте SteamID")
		return
	}
	if !g.Live(at) {
		stage("game", "CS2 запущена. Режим не подтверждён через GSI. Проверьте карту и при необходимости выполните exec dropdesk_dm")
		return
	}
	switch {
	case g.DM() && g.Map != "":
		if g.Map != x.Options.Map {
			stage("other", "DM на другой карте. Проверьте, что это ваша локальная тренировка")
			return
		}
		stage("dm", "GSI видит Deathmatch на "+g.Map+". Выберите наблюдение. Загрузку Scout проверьте в консоли")
	case g.Menu():
		stage("menu", "CS2 в меню. Если загрузка карты не началась, используйте команды из инструкции ниже")
	case g.Map != "":
		stage("other", "Игра передала другой режим. Проверьте локальную карту и параметры запуска")
	default:
		stage("game", "CS2 запущена. Ожидаем события Deathmatch")
	}
}
