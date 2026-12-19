package integration

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func put(t *testing.T, file, content string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(file), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(file, []byte(content), 0600); err != nil {
		t.Fatal(err)
	}
}
func TestVDF(t *testing.T) {
	dir := t.TempDir()
	const a = "76561198000000001"
	const b = "76561198000000002"
	data := `// no login names should leave the parser
 "users" {
  "` + a + `" { "AccountName" "PRIVATE_LOGIN" "PersonaName" "Тест \"1\"" "MostRecent" "1" }
  "` + b + `" { "AccountName" "PRIVATE_2" }
  "notanid" { "PersonaName" "bad" }
 }`
	file := filepath.Join(dir, "config", "loginusers.vdf")
	put(t, file, "\ufeff"+data)
	profiles, err := Profiles(dir)
	if err != nil || len(profiles) != 2 || profiles[0].Name != `Тест "1"` {
		t.Fatal(profiles, err)
	}
	raw, _ := json.Marshal(profiles)
	if strings.Contains(string(raw), "PRIVATE") {
		t.Fatal("login exposed")
	}
	put(t, file, data+"{")
	if _, err = Profiles(dir); err == nil {
		t.Fatal("accepted corrupt VDF")
	}
	second := filepath.Join(dir, "other")
	game := filepath.Join(second, "steamapps", "common", "Counter-Strike Global Offensive")
	put(t, filepath.Join(game, "game", "bin", "win64", "cs2.exe"), "")
	if err := os.MkdirAll(filepath.Join(game, "game", "csgo", "cfg"), 0755); err != nil {
		t.Fatal(err)
	}
	put(t, filepath.Join(dir, "steamapps", "libraryfolders.vdf"), fmt.Sprintf(`"libraryfolders" { "1" { "path" %q "apps" { "730" "5" } } }`, second))
	if f := FindGame(dir); f != game {
		exe, err := os.Stat(filepath.Join(game, "game", "bin", "win64", "cs2.exe"))
		cfg, cerr := os.Stat(filepath.Join(game, "game", "csgo", "cfg"))
		t.Fatalf("got %q expected %q local path=%v valid game=%v exe=%v err=%v cfg=%v error=%v", f, game, LocalRoot(game), IsGame(game), exe, err, cfg, cerr)
	}
}
func TestGSI(t *testing.T) {
	key := strings.Repeat("a", 64)
	r := NewReceiver(key)
	payload := fmt.Sprintf(`{"auth":{"token":"%s"},"provider":{"appid":730,"steamid":"76561198000000001"},"player":{"steamid":"76561198000000001","activity":"menu"}}`, key)
	send := func(data, origin string, want int) {
		req := httptest.NewRequest("POST", "http://"+GSIAddress+"/gsi", strings.NewReader(data))
		req.Header.Set("Origin", origin)
		rec := httptest.NewRecorder()
		r.ServeHTTP(rec, req)
		if rec.Code != want {
			t.Fatalf("code %d expected %d", rec.Code, want)
		}
	}
	send(strings.Replace(payload, key, "wrong", 1), "", 403)
	send(strings.Replace(payload, "730", "731", 1), "", 403)
	send(payload, "https://invalid.test", 403)
	send(payload, "", 200)
	if !r.Last().Menu() || !r.Last().Live(time.Now().Unix()) || r.Last().Live(time.Now().Unix()+30) {
		t.Fatal(r.Last())
	}
	send(strings.Replace(payload, "0001", "0002", 1), "", 200)
	if r.Last().Menu() {
		t.Fatal("spectator confused with user")
	}
	send(strings.Repeat("x", 130<<10), "", 400)
	root := t.TempDir()
	if err := os.Mkdir(filepath.Join(root, "cfg"), 0755); err != nil {
		t.Fatal(err)
	}
	if err := r.Install(root, false); err != nil || !r.Installed(root) {
		t.Fatal(err)
	}
	if err := r.Install(root, true); err != nil || r.Installed(root) {
		t.Fatal(err)
	}
	put(t, r.path(root), "foreign")
	if err := r.Install(root, true); err == nil {
		t.Fatal("removed unrelated config")
	}
}

func TestPrice(t *testing.T) {
	for s, n := range map[string]int64{"5,23 руб.": 523, "22 руб.": 2200, "0.50 ₽": 50, "1\u202f295,50 руб.": 129550, "100 RUB": 10000, "5,4 ₽": 540} {
		p, e := ParseRUB(s)
		if e != nil || p != n {
			t.Fatal(s, p, e)
		}
	}
	for _, s := range []string{"", "0,100 руб.", "-5 руб.", "99 CNY", "$12.2", "12", "1 2 3 ₽"} {
		if _, e := ParseRUB(s); e == nil {
			t.Fatal(s)
		}
	}
}

type transport func(*http.Request) (*http.Response, error)

func (f transport) RoundTrip(req *http.Request) (*http.Response, error) { return f(req) }
func TestMarketCache(t *testing.T) {
	m := NewMarket()
	calls := 0
	m.client.Transport = transport(func(r *http.Request) (*http.Response, error) {
		calls++
		if r.URL.Host != "steamcommunity.com" || r.URL.Query().Get("market_hash_name") != "Name & ???" || r.URL.Query().Get("currency") != "5" {
			t.Fatal(r.URL)
		}
		return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(`{"success":true,"lowest_price":"22,65 руб."}`))}, nil
	})
	for i := 0; i < 2; i++ {
		q, err := m.Lookup(context.Background(), "Name & ???")
		if err != nil || q.Price != 2265 || q.Cached != (i == 1) {
			t.Fatal(q, err)
		}
	}
	if calls != 1 {
		t.Fatal("cache bypass")
	}
}
func TestTelegramErrorCannotExposeToken(t *testing.T) {
	tok := "7654321:" + strings.Repeat("T", 35)
	c := client()
	c.Transport = transport(func(r *http.Request) (*http.Response, error) {
		if r.Method != "POST" || r.URL.Host != "api.telegram.org" {
			t.Fatal("invalid transport")
		}
		return nil, errors.New("sensitive " + tok)
	})
	e := postMessage(context.Background(), c, tok, "-12345", "test")
	if e == nil || strings.Contains(e.Error(), tok) {
		t.Fatal("token leak")
	}
}
func TestLivePrice(t *testing.T) {
	if os.Getenv("DROPDESK_LIVE_MARKET") != "1" {
		t.Skip("requires explicit live check")
	}
	q, e := NewMarket().Lookup(context.Background(), "Recoil Case")
	if e != nil || q.Price <= 0 {
		t.Fatal(q, e)
	}
	t.Logf("Recoil Case %d kopecks", q.Price)
}

func TestPersonalStatsAndConfigUpgrade(t *testing.T) {
	key := strings.Repeat("a", 64)
	r := NewReceiver(key)
	msg := `{"provider":{"appid":730,"steamid":"76561198000003654"},"auth":{"token":"` + key + `"},"map":{"mode":"deathmatch","name":"de_mirage","phase":"live"},"player":{"steamid":"76561198000003654","activity":"playing","match_stats":{"kills":12,"assists":3,"deaths":4,"score":70}}}`
	post := func(raw string) Telemetry {
		rec := httptest.NewRecorder()
		r.ServeHTTP(rec, httptest.NewRequest("POST", "http://"+GSIAddress+"/gsi", strings.NewReader(raw)))
		if rec.Code != 200 {
			t.Fatal(rec.Code)
		}
		return r.Last()
	}
	g := post(msg)
	if g.Stats == nil || g.Stats.Kills != 12 || g.Stats.Score != 70 {
		t.Fatal(g)
	}
	for _, bad := range []string{strings.Replace(msg, "3654", "3655", 1), strings.Replace(msg, "playing", "menu", 1), strings.Replace(msg, "deathmatch", "casual", 1), strings.Replace(msg, "12", "-1", 1)} {
		if post(bad).Stats != nil {
			t.Error("wrong totals")
		}
	}
	dir := t.TempDir()
	legacy := strings.Replace(string(r.config()), "        \"player_match_stats\" \"1\"\n", "", 1)
	put(t, r.path(dir), legacy)
	if old, ok := r.ownedConfig(dir); !old || !ok {
		t.Fatal("old config not recognized")
	}
	if err := r.Install(dir, false); err != nil {
		t.Fatal(err)
	}
	if old, ok := r.ownedConfig(dir); old || !ok {
		t.Fatal("config not upgraded")
	}
	if NewReceiver(strings.Repeat("b", 64)).Install(dir, false) == nil {
		t.Fatal("foreign config overwritten")
	}
}
