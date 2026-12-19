package service

import (
	"errors"
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/borodota/cs2bot/internal/desk"
	"github.com/borodota/cs2bot/internal/integration"
	"github.com/borodota/cs2bot/internal/platform"
)

func TestStateMachine(t *testing.T) {
	st := Demo().record.State
	st.Settings.AutoLaunch = true
	if err := st.Apply(time.Now(), "start", desk.Command{}); err != nil {
		t.Fatal(err)
	}
	var track tracker
	var p platform.Processes
	var g integration.Telemetry
	want := func(at int64, phase, launch string, pause bool) decision {
		t.Helper()
		d := track.observe(at, st, p, g)
		if d.phase != phase || d.launch != launch || d.pause != pause {
			t.Fatalf("at %d: %+v", at, d)
		}
		return d
	}
	want(1, "steam", "steam", false)
	want(2, "steam", "", false)
	p.Steam = true
	p.ID = st.Accounts[1].ID
	want(3, "login", "", false)
	p.ID = st.Run.Current
	want(6, "verified", "", false)
	want(8, "verified", "", false)
	want(9, "starting", "game", false)
	want(158, "starting", "", false)
	want(159, "timeout", "", true)
	p.GamePID = 123
	want(165, "waiting", "", false)
	g = integration.Telemetry{ID: st.Accounts[1].ID, Activity: "menu", At: 166}
	want(166, "mismatch", "", false)
	g.ID = p.ID
	want(168, "menu", "", false)
	g.Activity = "playing"
	g.Map = "de_ancient"
	g.Mode = "competitive"
	want(169, "other", "", false)
	g.Mode = "deathmatch"
	g.Phase = "live"
	want(172, "dm", "", false)
	g.Phase = "gameover"
	if !want(181, "over", "", false).alert {
		t.Fatal("missing DM alert")
	}
	if want(182, "over", "", false).alert {
		t.Fatal("repeated DM alert")
	}
	want(183, "waiting", "", false)
	p.Hung = true
	want(202, "check", "", false)
	want(231, "check", "", false)
	want(232, "hung", "", true)
	p.Hung = false
	want(233, "waiting", "", false)
	p.GamePID = 0
	want(236, "check", "", false)
	want(240, "lost", "", true)
	st.Pause(time.Now().Unix(), "pause")
	want(260, "", "", false)
}

type failSave struct{}

func (failSave) Save(desk.Record) error { return errors.New("test disk full") }

func TestNoPhantomDropOnSaveFailure(t *testing.T) {
	s := Demo()
	s.db = failSave{}
	before := s.Snapshot()
	_, err := s.Call("mark", fmt.Sprintf(`{"id":"%s","confirm":true,"week":%d}`, before.Accounts[0].ID, before.Week))
	if err == nil || s.Snapshot().Total.Drops != before.Total.Drops {
		t.Fatal("failed transaction displayed")
	}
}

func TestNoSecretsInSnapshot(t *testing.T) {
	s := Demo()
	s.record.GSIKey = strings.Repeat("x", 64)
	s.record.TelegramCipher = "secret-cipher"
	raw, err := s.Call("snapshot", "{}")
	if err != nil || strings.Contains(raw, s.record.GSIKey) || strings.Contains(raw, s.record.TelegramCipher) {
		t.Fatal("snapshot leaked a secret")
	}
	for _, op := range []string{"quote", "telegramTest", "import", "openGame", "openSteam", "gsiInstall", "scan"} {
		if _, err = s.Call(op, "{}"); !errors.Is(err, errDemo) {
			t.Fatal(op, err)
		}
	}
}

func TestNoDoubleClaimOnConcurrentButtons(t *testing.T) {
	s := Demo()
	body := fmt.Sprintf(`{"id":"%s","confirm":true,"week":%d}`, s.record.State.Accounts[0].ID, s.record.State.Week)
	result := make(chan error, 30)
	for i := 0; i < 30; i++ {
		go func() { _, e := s.Call("mark", body); result <- e }()
	}
	success := 0
	for i := 0; i < 30; i++ {
		if <-result == nil {
			success++
		}
	}
	if success != 1 || s.Snapshot().Total.Drops != 2 {
		t.Fatal("duplicate claims", success)
	}
}
