package integration

import (
	"bytes"
	"context"
	"crypto/subtle"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"github.com/borodota/cs2bot/internal/desk"
)

const GSIAddress = "127.0.0.1:37831"
const GSIFile = "gamestate_integration_dropdesk.cfg"

// Only personal match totals for the verified local player. These are
// transient counters, never treated as profile XP or proof of a reward.
type MatchStats struct {
	Kills   int `json:"kills"`
	Assists int `json:"assists"`
	Deaths  int `json:"deaths"`
	Score   int `json:"score"`
}

type Telemetry struct {
	Stats    *MatchStats `json:"stats,omitempty"`
	ID       string      `json:"id"`
	Activity string      `json:"activity"`
	Map      string      `json:"map"`
	Mode     string      `json:"mode"`
	Phase    string      `json:"phase"`
	At       int64       `json:"at"`
}

func (p Telemetry) Live(at int64) bool { return p.At > 0 && p.At <= at && at-p.At <= 16 }
func (p Telemetry) Menu() bool         { return p.Activity == "menu" && p.Map == "" }
func (p Telemetry) DM() bool {
	return p.Mode == "deathmatch" || p.Mode == "deathmatch_short" || p.Mode == "dm"
}

type Receiver struct {
	key  string
	mu   sync.RWMutex
	last Telemetry
}

func NewReceiver(key string) *Receiver { return &Receiver{key: key} }

func (r *Receiver) Last() Telemetry { r.mu.RLock(); defer r.mu.RUnlock(); return r.last }
func (r *Receiver) Reset()          { r.mu.Lock(); r.last = Telemetry{}; r.mu.Unlock() }

func (r *Receiver) Listen(ctx context.Context) error {
	l, err := net.Listen("tcp4", GSIAddress)
	if err != nil {
		return errors.New("Локальный порт 37831 занят. GSI недоступен")
	}
	server := &http.Server{Handler: r, ReadTimeout: 4 * time.Second, WriteTimeout: 4 * time.Second, IdleTimeout: 15 * time.Second, MaxHeaderBytes: 4096}
	go func() { <-ctx.Done(); _ = server.Close() }()
	go func() { _ = server.Serve(l) }()
	return nil
}
func (r *Receiver) ServeHTTP(w http.ResponseWriter, req *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	if req.URL.Path != "/gsi" || req.Method != http.MethodPost || req.Host != GSIAddress || req.Header.Get("Origin") != "" {
		w.WriteHeader(http.StatusForbidden)
		return
	}
	var body struct {
		Auth     struct{ Token string }
		Provider struct {
			AppID   int
			SteamID string
		}
		Map    struct{ Name, Mode, Phase string }
		Player struct {
			SteamID, Activity string
			Stats             *MatchStats `json:"match_stats"`
		}
	}
	data, err := io.ReadAll(http.MaxBytesReader(w, req.Body, 128<<10))
	if err != nil || json.Unmarshal(data, &body) != nil {
		w.WriteHeader(http.StatusBadRequest)
		return
	}
	if len(r.key) != 64 || subtle.ConstantTimeCompare([]byte(body.Auth.Token), []byte(r.key)) != 1 ||
		body.Provider.AppID != 730 || !desk.ValidID(body.Provider.SteamID) {
		w.WriteHeader(http.StatusForbidden)
		return
	}
	norm := func(s string) string {
		if !desk.CleanText(s, 80) {
			return ""
		}
		return strings.ToLower(s)
	}
	// Spectated players have different IDs. Only the provider identifies
	// the connected account. Do not assign a spectated player's activity to it.
	activity := ""
	if body.Player.SteamID == body.Provider.SteamID {
		activity = norm(body.Player.Activity)
	}
	t := Telemetry{ID: body.Provider.SteamID, Activity: activity, Map: norm(body.Map.Name), Mode: norm(body.Map.Mode), Phase: norm(body.Map.Phase), At: time.Now().Unix()}
	if activity == "playing" && t.DM() && t.Map != "" && body.Player.Stats != nil {
		m := body.Player.Stats
		if min(m.Kills, m.Deaths, m.Assists) >= 0 && max(m.Kills, m.Deaths, m.Assists) <= 1000000 && m.Score >= -100000000 && m.Score <= 100000000 {
			t.Stats = m
		}
	}
	r.mu.Lock()
	r.last = t
	r.mu.Unlock()
	w.WriteHeader(http.StatusOK)
}

func (r *Receiver) config() []byte {
	return []byte(fmt.Sprintf(`"DropDesk v1"
{
    "uri" "http://%s/gsi"
    "timeout" "3.0"
    "buffer" "0.5"
    "throttle" "1.0"
    "heartbeat" "5.0"
    "auth" { "token" "%s" }
    "data"
    {
        "provider" "1"
        "map" "1"
        "player_id" "1"
        "player_match_stats" "1"
    }
}
`, GSIAddress, r.key))
}

func (r *Receiver) path(dir string) string { return filepath.Join(dir, "cfg", GSIFile) }
func (r *Receiver) Installed(dir string) bool {
	_, ok := r.ownedConfig(dir)
	return ok
}

// Recognize the previous release only with this installation's exact key.
func (r *Receiver) ownedConfig(dir string) (legacy, ok bool) {
	if dir == "" {
		return false, false
	}
	info, err := os.Lstat(r.path(dir))
	if err != nil || !info.Mode().IsRegular() || info.Size() > 4096 {
		return false, false
	}
	b, err := os.ReadFile(r.path(dir))
	if err != nil {
		return false, false
	}
	cfg := r.config()
	old := bytes.Replace(cfg, []byte("        \"player_match_stats\" \"1\"\n"), nil, 1)
	if bytes.Equal(b, old) {
		return true, true
	}
	return false, bytes.Equal(b, cfg)
}

func (r *Receiver) Install(dir string, remove bool) error {
	if dir == "" {
		return errors.New("Сначала укажите папку CS2")
	}
	name := r.path(dir)
	_, err := os.Lstat(name)
	if err == nil {
		if legacy, owned := r.ownedConfig(dir); !owned {
			return errors.New("Уже существует другая версия " + GSIFile + ". Проверьте её вручную")
		} else if legacy && !remove {
			return desk.AtomicWrite(name, r.config())
		}
		if remove {
			r.Reset()
			return os.Remove(name)
		}
		return nil
	}
	if !errors.Is(err, fs.ErrNotExist) {
		return err
	}
	if remove {
		return nil
	}
	f, err := os.OpenFile(name, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if err != nil {
		return err
	}
	_, err = f.Write(r.config())
	if err = errors.Join(err, f.Close()); err != nil {
		_ = os.Remove(name)
	}
	return err
}
