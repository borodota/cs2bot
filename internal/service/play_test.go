package service

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/borodota/cs2bot/internal/desk"
	"github.com/borodota/cs2bot/internal/integration"
	"github.com/borodota/cs2bot/internal/platform"
	"github.com/borodota/cs2bot/internal/practice"
)

type testSystem struct {
	platform.Host
	obs      platform.Processes
	attempts []string
}

func (p *testSystem) Processes() (platform.Processes, error) { return p.obs, nil }
func (p *testSystem) OpenSteam(bool) error                   { p.attempts = append(p.attempts, "steam"); return nil }
func (p *testSystem) StartSteamFor(id string) error {
	p.attempts = append(p.attempts, "steam "+id)
	return nil
}
func (p *testSystem) StartPractice(o practice.Options, id string) error {
	p.attempts = append(p.attempts, "dm "+o.Map+" "+id)
	return nil
}
func setupLaunch(t *testing.T) (*Service, *testSystem, *int64, PlayRequest) {
	t.Helper()
	root := t.TempDir()
	csgo := filepath.Join(root, "game", "csgo")
	for _, dir := range []string{filepath.Join(csgo, "cfg"), filepath.Join(root, "game", "bin", "win64")} {
		if err := os.MkdirAll(dir, 0755); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(filepath.Join(root, "game", "bin", "win64", "cs2.exe"), nil, 0600); err != nil {
		t.Fatal(err)
	}
	host := &testSystem{}
	at := time.Date(2026, 12, 17, 5, 0, 0, 0, time.UTC).Unix()
	st := desk.New(time.Unix(at, 0))
	st.Settings.SteamDir = root
	st.Settings.GameDir = root
	id := "76561198000003654"
	st.Accounts = []desk.Account{{ID: id, Name: "Профиль", Enabled: true}}
	s := &Service{host: host, record: desk.Record{State: st}, now: func() time.Time { return time.Unix(at, 0) }, receiver: integration.NewReceiver(strings.Repeat("a", 64))}
	s.live.Listening = true
	return s, host, &at, PlayRequest{ID: id, Options: practice.Default(), Hint: true, GSI: true}
}

func TestPlaySelected(t *testing.T) {
	s, host, at, r := setupLaunch(t)
	if err := s.beginPlay(r); err != nil {
		t.Fatal(err)
	}
	if s.play.Phase != "steam" || !s.live.GSI || s.live.Bots != 8 {
		t.Fatal(s.play, s.live)
	}
	if err := s.beginPlay(r); err == nil {
		t.Fatal("double launch")
	}
	tick := func(delta int64) {
		*at += delta
		s.sample(*at, host.obs, s.receiver.Last())
	}
	host.obs = platform.Processes{Steam: true, ID: "76561198000000012"}
	tick(5)
	tick(5)
	if len(host.attempts) != 1 || s.play.Phase != "login" {
		t.Fatal(host.attempts)
	}
	host.obs.ID = r.ID
	tick(1)
	tick(1)
	if len(host.attempts) != 1 {
		t.Fatal("premature launch")
	}
	tick(2)
	tick(3)
	if fmt.Sprint(host.attempts) != "[steam "+r.ID+" dm de_dust2 "+r.ID+"]" {
		t.Fatal(host.attempts)
	}
	host.obs.GamePID = 123
	tick(1)
	if s.play.Phase != "game" {
		t.Fatal(s.play)
	}
	g := integration.Telemetry{ID: r.ID, Mode: "deathmatch", Map: r.Options.Map, At: *at}
	s.sample(*at, host.obs, g)
	if s.play.Phase != "dm" || len(s.record.State.History) != 0 {
		t.Fatal(s.play)
	}
	host.obs.GamePID = 0
	tick(2)
	tick(5)
	if s.play.Phase != "ended" || len(host.attempts) != 2 {
		t.Fatal(s.play)
	}
}
func TestCancelAndRejectPractice(t *testing.T) {
	s, h, at, r := setupLaunch(t)
	h.obs.GamePID = 13
	if s.beginPlay(r) == nil {
		t.Fatal("overrode running game")
	}
	h.obs.GamePID = 0
	invalid := r
	invalid.Options.Map = "de_dust2;anything"
	if s.beginPlay(invalid) == nil {
		t.Fatal("invalid map")
	}
	if err := s.beginPlay(r); err != nil {
		t.Fatal(err)
	}
	if _, err := s.Call("cancelPlay", "{}"); err != nil {
		t.Fatal(err)
	}
	h.obs = platform.Processes{Steam: true, ID: r.ID}
	s.sample(*at+20, h.obs, s.receiver.Last())
	s.sample(*at+30, h.obs, s.receiver.Last())
	if len(h.attempts) != 1 || s.play.active() {
		t.Fatal("cancelled session kept launching")
	}
}
