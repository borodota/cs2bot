package service

import (
	"errors"
	"fmt"

	"github.com/borodota/cs2bot/internal/desk"
	"github.com/borodota/cs2bot/internal/integration"
	"github.com/borodota/cs2bot/internal/platform"
)

type launcher interface {
	StartSteamFor(string) error
	StartOnline(integration.Destination, string) error
}

type PlayRequest struct {
	ID     string                  `json:"id"`
	Target integration.Destination `json:"target"`
	GSI    bool                    `json:"gsi"`
	Hint   bool                    `json:"hint"`
	Watch  bool                    `json:"watch"`
}
type Play struct {
	PlayRequest
	Phase                                   string `json:"phase"`
	Note                                    string `json:"note"`
	Started                                 int64  `json:"started"`
	verifiedAt, launchAt, missingAt, hungAt int64
	pid                                     uint32
}

func (p Play) Active() bool { return p.ID != "" && p.Phase != "error" && p.Phase != "ended" }

func (s *Service) beginPlay(c PlayRequest) error {
	if s.demo {
		return errDemo
	}
	if s.play.Active() {
		return errors.New("Уже есть активный запуск. Сначала отмените его")
	}
	if s.record.State.Run.Mode == desk.Running {
		return errors.New("Сначала поставьте очередь на паузу")
	}
	a := s.record.State.Account(c.ID)
	if a == nil {
		return errors.New("Выберите аккаунт Steam")
	}
	obs, err := s.host.Processes()
	if err != nil {
		return errors.New("Не удалось проверить процессы Steam и CS2")
	}
	now := s.now().Unix()
	if c.Watch {
		// A separate user action can attach to an existing game, but cannot
		// request a connection, install files or launch a second instance.
		if obs.GamePID == 0 || !obs.Steam || obs.ID != c.ID {
			return errors.New("Для отслеживания откройте CS2 под выбранным профилем")
		}
		s.live.Processes = obs
		s.play = Play{PlayRequest: PlayRequest{ID: c.ID, Watch: true, GSI: true}, Started: now, pid: obs.GamePID, launchAt: now}
		s.log("info", a.Name+" · отслеживание уже открытой CS2")
		s.watchPlay(now, obs, s.receiver.Last())
		return nil
	}
	if _, err = c.Target.LaunchArgs(); err != nil {
		return err
	}
	if obs.GamePID != 0 {
		return errors.New("Для нового запуска закройте CS2. Текущий матч можно отслеживать без перезапуска")
	}
	app, ok := s.host.(launcher)
	if !ok {
		return errors.New("Запуск доступен только на Windows")
	}
	if c.GSI {
		if !s.live.Listening {
			return errors.New("Порт GSI занят. Отключите отслеживание или освободите порт 37831")
		}
		s.discover()
		dir := integration.CSGODir(s.live.GameDir)
		if dir == "" {
			return errors.New("Для GSI укажите папку Counter-Strike Global Offensive, содержащую game, или отключите отслеживание")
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
	s.play = Play{PlayRequest: c, Started: now}
	s.live.Processes = obs
	target := "DM · настройки подбора Valve"
	if c.Target.Kind == integration.Community {
		target = "сервер сообщества · " + c.Target.Address
	}
	s.log("info", a.Name+" · "+target)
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
	if phase == "over" {
		s.enqueue(note)
	}
	s.log(kind, note)
}

// This one-profile launch never resumes on restart. A process, an attempted
// launch or a configured preference is not evidence that a match was joined.
func (s *Service) watchPlay(at int64, p platform.Processes, g integration.Telemetry) {
	x := &s.play
	if !x.Active() {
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
		if err := client.StartOnline(x.Target, x.ID); err != nil {
			stage("error", err.Error())
			return
		}
		x.launchAt = at
		s.receiver.Reset()
		if x.Target.Kind == integration.Community {
			stage("start", "Steam получил запрос на запуск CS2 с подключением к "+x.Target.Address+". Проверьте подтверждение в клиенте")
		} else {
			stage("start", "Запуск CS2 с настройками «Боя насмерть». В игре откройте «Подбор матча» и нажмите «Начать»")
		}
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
	if !p.Steam || p.ID != x.ID || x.GSI && g.Live(at) && g.ID != x.ID {
		stage("mismatch", "Активный профиль отличается от выбранного. Проверьте SteamID")
		return
	}
	if !x.GSI {
		stage("game", "CS2 запущена. Отслеживание режима выключено")
		return
	}
	if !g.Live(at) || (!x.Watch && g.At < x.launchAt) {
		stage("game", "CS2 запущена. Свежих данных GSI пока нет. Проверьте игру")
		return
	}
	switch {
	case g.DM() && g.Map != "":
		switch {
		case g.Phase == "gameover":
			stage("over", "Матч на "+g.Map+" завершён. Опыт и награды проверьте в CS2")
		case g.Phase == "warmup":
			stage("warmup", "Разминка DM на "+g.Map)
		case g.Activity == "playing":
			stage("dm", "CS2 сообщает о вашем участии в Deathmatch на "+g.Map)
		default:
			stage("loaded", "Загружена карта DM · "+g.Map+". Участие выбранного игрока пока не подтверждено")
		}
	case g.Menu():
		if x.Target.Kind == integration.Community {
			stage("menu", "CS2 в меню. Если соединение не началось, проверьте доступность сервера и повторите команду connect "+x.Target.Address+" в консоли")
		} else {
			stage("menu", "В CS2 откройте «Играть» → «Подбор матча» → «Бой насмерть». Проверьте группу карт и нажмите «Начать». Поиск не виден через GSI")
		}
	case g.Map != "":
		stage("other", fmt.Sprintf("Карта %s · режим %s. CS2 не подтвердила Deathmatch", g.Map, g.Mode))
	default:
		stage("game", "CS2 открыта. Ожидаем данные карты")
	}
}
