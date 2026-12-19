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
func (p *testSystem) StartOnline(o integration.Destination, id string) error {
	p.attempts = append(p.attempts, "dm "+o.Kind+" "+o.Group+" "+o.Address+" "+id)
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
	return s, host, &at, PlayRequest{ID: id, Target: integration.Destination{Kind: integration.Official, Group: "mg_casualalpha"}, Hint: true, GSI: true}
}

func TestPlaySelected(t *testing.T) {
	s, host, at, r := setupLaunch(t)
	if err := s.beginPlay(r); err != nil {
		t.Fatal(err)
	}
	if s.play.Phase != "steam" || !s.live.GSI || s.live.Bots != 0 {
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
	if fmt.Sprint(host.attempts) != "[steam "+r.ID+" dm official mg_casualalpha  "+r.ID+"]" {
		t.Fatal(host.attempts)
	}
	host.obs.GamePID = 123
	tick(1)
	if s.play.Phase != "game" {
		t.Fatal(s.play)
	}
	g := integration.Telemetry{ID: r.ID, Mode: "deathmatch", Map: "de_dust2", Activity: "playing", At: *at}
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
func TestCancelAndRejectInvalidLaunch(t *testing.T) {
	s, h, at, r := setupLaunch(t)
	h.obs.GamePID = 13
	if s.beginPlay(r) == nil {
		t.Fatal("overrode running game")
	}
	h.obs.GamePID = 0
	invalid := r
	invalid.Target.Group = "de_dust2;anything"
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
	if len(h.attempts) != 1 || s.play.Active() {
		t.Fatal("cancelled session kept launching")
	}
}

func TestNoPracticeInstallOnline(t *testing.T) {
	for _, kind := range []string{integration.Official, integration.Community} {
		t.Run(kind, func(t *testing.T) {
			s, h, at, r := setupLaunch(t)
			h.obs = platform.Processes{Steam: true, ID: r.ID}
			if kind == integration.Community {
				r.Target = integration.Destination{Kind: kind, Address: "104.128.48.8:27115"}
			}
			if err := s.beginPlay(r); err != nil {
				t.Fatal(err)
			}
			dir := integration.CSGODir(s.record.State.Settings.GameDir)
			var files []string
			if err := filepath.WalkDir(dir, func(path string, d os.DirEntry, e error) error {
				if e == nil && !d.IsDir() {
					files = append(files, d.Name())
				}
				return e
			}); err != nil || len(files) != 1 || files[0] != integration.GSIFile {
				t.Fatal(files, err)
			}
			s.sample(*at+4, h.obs, integration.Telemetry{})
			if len(h.attempts) != 1 || !strings.HasPrefix(h.attempts[0], "dm "+kind+" ") {
				t.Fatal(h.attempts)
			}
			h.obs.GamePID = 123
			g := integration.Telemetry{ID: r.ID, Activity: "menu", At: *at + 6}
			s.sample(*at+6, h.obs, g)
			if s.play.Phase != "menu" {
				t.Fatal(s.play)
			}
			g.Map = "de_ancient"
			g.Activity = "playing"
			g.Mode = "competitive"
			s.sample(*at+7, h.obs, g)
			if s.play.Phase != "other" {
				t.Fatal(s.play)
			}
			g.Mode = "deathmatch"
			g.Activity = ""
			s.sample(*at+8, h.obs, g)
			if s.play.Phase != "loaded" {
				t.Fatal(s.play)
			}
			g.Activity = "playing"
			g.Phase = "warmup"
			s.sample(*at+9, h.obs, g)
			if s.play.Phase != "warmup" {
				t.Fatal(s.play)
			}
			g.Phase = "live"
			s.sample(*at+10, h.obs, g)
			if s.play.Phase != "dm" {
				t.Fatal(s.play)
			}
			g.Phase = "gameover"
			s.sample(*at+11, h.obs, g)
			if s.play.Phase != "over" || len(s.record.State.History) != 0 {
				t.Fatal(s.play)
			}
			g.ID = "76561198000003655"
			s.sample(*at+12, h.obs, g)
			if s.play.Phase != "mismatch" {
				t.Fatal(s.play)
			}
			g.ID = r.ID
			s.sample(*at+30, h.obs, g)
			if s.play.Phase != "game" {
				t.Fatal("stale telemetry", s.play)
			}
			if len(h.attempts) != 1 {
				t.Fatal("relaunched", h.attempts)
			}
		})
	}
}

func TestAttachDoesNotLaunchAndOptionalGSI(t *testing.T) {
	s, h, at, r := setupLaunch(t)
	r.Watch = true
	h.obs = platform.Processes{Steam: true, ID: "76561198000003655", GamePID: 123}
	if s.beginPlay(r) == nil {
		t.Fatal("wrong account")
	}
	h.obs.ID = r.ID
	if e := s.beginPlay(r); e != nil {
		t.Fatal(e)
	}
	if len(h.attempts) != 0 || s.live.GSI || !s.play.Active() {
		t.Fatal(h.attempts, s.live)
	}
	if _, e := s.Call("cancelPlay", "{}"); e != nil {
		t.Fatal(e)
	}
	r.GSI = false
	r.Watch = false
	h.obs.GamePID = 0
	s.record.State.Settings.GameDir = ""
	if e := s.beginPlay(r); e != nil {
		t.Fatal(e)
	}
	s.sample(*at+5, h.obs, integration.Telemetry{})
	h.obs.GamePID = 44
	s.sample(*at+8, h.obs, integration.Telemetry{ID: r.ID, Mode: "deathmatch", Activity: "playing", Map: "de_mirage", At: *at + 8})
	if s.play.Phase != "game" || s.live.GSI || len(h.attempts) != 1 {
		t.Fatal(s.play, h.attempts)
	}
}

func TestQueueOpensOnlyMatchingUserAndSkipsClaimed(t *testing.T) {
	s, h, at, r := setupLaunch(t)
	const other = "76561198000003655"
	if _, err := s.Call("add", `{"name":"Другой","id":"76561198000003655"}`); err != nil {
		t.Fatal(err)
	}
	if _, err := s.Call("start", "{}"); err != nil {
		t.Fatal(err)
	}
	h.obs = platform.Processes{Steam: true, ID: other}
	tick := func() { *at += 4; s.sample(*at, h.obs, integration.Telemetry{}) }
	tick()
	tick()
	if len(h.attempts) > 0 {
		t.Fatal(h.attempts)
	}
	h.obs.ID = r.ID
	tick()
	tick()
	tick()
	if len(h.attempts) != 1 || !strings.HasPrefix(h.attempts[0], "dm official ") {
		t.Fatal(h.attempts)
	}
	if _, err := s.Call("mark", fmt.Sprintf(`{"id":"%s","week":%d,"confirm":true}`, r.ID, s.record.State.Week)); err != nil {
		t.Fatal(err)
	}
	tick()
	tick()
	if s.record.State.Run.Current != other || len(h.attempts) != 1 {
		t.Fatal(s.record.State.Run, h.attempts)
	}
	h.obs.ID = other
	tick()
	tick()
	if len(h.attempts) != 2 || !strings.HasSuffix(h.attempts[1], other) {
		t.Fatal(h.attempts)
	}
}
