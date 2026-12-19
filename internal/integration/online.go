package integration

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/netip"
	"slices"
	"strings"
	"sync"
	"time"

	"github.com/borodota/cs2bot/internal/desk"
)

const (
	Official  = "official"
	Community = "community"
)

// Destination describes a user-initiated Steam launch. Official matchmaking
// owns server assignment. Only a user-selected community endpoint can use
// +connect. Never turn arbitrary UI text or directory data into a command.
type Destination struct {
	Kind    string `json:"kind"`
	Group   string `json:"group"`
	Address string `json:"address"`
}

func (d Destination) LaunchArgs() ([]string, error) {
	args := []string{"-applaunch", "730"}
	switch d.Kind {
	case Official:
		if d.Address != "" {
			return nil, errors.New("В официальном подборе адрес сервера определяет CS2")
		}
		// These are archived menu preferences in the current client. An existing
		// lobby can override them. They do not start a search or create a map.
		args = append(args, "+ui_playsettings_mode_official_v20", "deathmatch")
		switch d.Group {
		case "":
			return args, nil
		case "mg_casualalpha", "mg_casualdelta", "mg_casualsigma", "mg_hostage", "mg_de_cbble":
			return append(args, "+ui_playsettings_maps_official_deathmatch", d.Group), nil
		default:
			return nil, errors.New("Неизвестная группа карт для подбора CS2")
		}
	case Community:
		if d.Group != "" || !PublicServer(d.Address) {
			return nil, errors.New("Введите публичный IPv4 и порт сервера в формате IP:порт. Вставлять пароль или команду не нужно")
		}
		return append(args, "+connect", d.Address), nil
	default:
		return nil, errors.New("Выберите подбор Valve или сервер сообщества")
	}
}

// Exclude private and special-purpose IPv4 blocks and privileged ports.
// Accept only a canonical address, with no trailing command or arguments.
var specialNetworks = func() []netip.Prefix {
	var out []netip.Prefix
	for _, s := range []string{"0.0.0.0/8", "100.64.0.0/10", "192.0.0.0/24", "192.0.2.0/24", "192.88.99.0/24", "198.18.0.0/15", "198.51.100.0/24", "203.0.113.0/24", "240.0.0.0/4"} {
		out = append(out, netip.MustParsePrefix(s))
	}
	return out
}()

func PublicServer(address string) bool {
	ap, e := netip.ParseAddrPort(address)
	ip := ap.Addr()
	return e == nil && ip.Is4() && ip.IsGlobalUnicast() && !ip.IsPrivate() && ap.Port() >= 1024 && ap.String() == address &&
		!slices.ContainsFunc(specialNetworks, func(n netip.Prefix) bool { return n.Contains(ip) })
}

type Server struct {
	Online  *Occupancy `json:"online,omitempty"`
	Address string     `json:"gs_ip"`
	City    string     `json:"gs_location"`
	Mode    string     `json:"gs_type"`
	Map     string     `json:"gs_map"`
	Region  string     `json:"gs_region"`
}

// Occupancy comes only from the public operator's cards. Humans and bots
// are distinct numbers. Never substitute zero for unknown or outdated data.
type Occupancy struct {
	Humans   int   `json:"humans"`
	Bots     int   `json:"bots"`
	Capacity int   `json:"capacity"`
	Seen     int64 `json:"seen"`
}

type Directory struct {
	mu      sync.Mutex
	client  *http.Client
	last    []Server
	loaded  time.Time
	lastErr error
}

func NewDirectory() *Directory { return &Directory{client: client()} }

const cardsURL = "https://warmupserver.net/api/servercards/query.php"

// The user asks for a single list. No background refresh, discovery packets,
// per-host queries, Steam data, cookies, locations or query strings.
func (d *Directory) Servers(ctx context.Context) ([]Server, error) {
	d.mu.Lock()
	defer d.mu.Unlock()
	if time.Since(d.loaded) < 30*time.Second {
		return d.last, d.lastErr
	}
	d.last, d.lastErr = d.load(ctx)
	d.loaded = time.Now()
	return d.last, d.lastErr
}

func (d *Directory) load(ctx context.Context) ([]Server, error) {
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, cardsURL, nil)
	if err != nil {
		return nil, err
	}
	request.Header.Set("Accept", "application/json")
	request.Header.Set("User-Agent", "DropDesk/0.3 (CS2 server selector)")
	resp, err := d.client.Do(request)
	if err != nil {
		return nil, errors.New("Не удалось открыть WarmupServer. Введите адрес вручную")
	}
	defer resp.Body.Close()
	if resp.StatusCode == http.StatusOK {
		if rows, e := parseCards(resp.Body, time.Now().Unix()); e == nil {
			return rows, nil
		}
	} else if resp.StatusCode != http.StatusNotFound && resp.StatusCode != http.StatusGone {
		return nil, errors.New("Онлайн WarmupServer недоступен. Можно вставить адрес вручную")
	}
	// The public page still offers the list of addresses if the optional
	// player count feed changes format. It cannot confirm occupancy.
	return staticServers(ctx)
}

func parseCards(r io.Reader, now int64) ([]Server, error) {
	var response struct {
		OK        bool `json:"ok"`
		Demo      bool `json:"demo"`
		Stale     bool `json:"stale"`
		Reachable bool `json:"api_reachable"`
		Cards     []struct {
			Address                 string `json:"ip"`
			Region, City, Map, Mode string
			Live                    *struct {
				Humans    *int   `json:"server_current_users"`
				Bots      *int   `json:"server_current_bots"`
				Capacity  int    `json:"server_total_shown_slots"`
				At        int64  `json:"last_seen_timestamp"`
				Freshness string `json:"freshness"`
			} `json:"live"`
		} `json:"cards"`
	}
	const size = 2 << 20
	b, err := io.ReadAll(io.LimitReader(r, size+1))
	if err != nil || len(b) > size || json.Unmarshal(b, &response) != nil || !response.OK || response.Demo || len(response.Cards) > 1000 {
		return nil, errors.New("Не удалось прочитать текущие данные серверов")
	}
	rows := make([]Server, 0, len(response.Cards))
	for _, c := range response.Cards {
		s := Server{Address: c.Address, Region: c.Region, City: c.City, Map: c.Map, Mode: c.Mode}
		l := c.Live
		if !response.Stale && response.Reachable && l != nil && l.Freshness == "fresh" && l.At >= now-120 && l.At <= now+10 &&
			l.Humans != nil && l.Bots != nil && min(*l.Humans, *l.Bots) >= 0 && max(*l.Humans, *l.Bots, l.Capacity) <= 128 && l.Capacity > 0 {
			s.Online = &Occupancy{Humans: *l.Humans, Bots: *l.Bots, Capacity: l.Capacity, Seen: l.At}
		}
		rows = append(rows, s)
	}
	return validatedServers(rows)
}

// Read the public list on demand, never execute a page or probe game hosts.
// No cookies, Steam identifiers, credentials or search terms are sent.
func staticServers(ctx context.Context) ([]Server, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, "https://warmupserver.net/", nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Accept", "text/html")
	req.Header.Set("User-Agent", "DropDesk/0.3 (CS2 server selector)")
	resp, err := client().Do(req)
	if err != nil {
		return nil, errors.New("Не удалось открыть WarmupServer. Можно вставить адрес вручную")
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, errors.New("Каталог WarmupServer недоступен. Используйте адрес сервера")
	}
	return serverList(resp.Body)
}

func serverList(r io.Reader) ([]Server, error) {
	const size = 1 << 20
	bad := errors.New("Нет подходящих серверов или формат каталога изменился. Введите адрес вручную")
	b, err := io.ReadAll(io.LimitReader(r, size+1))
	if err != nil || len(b) > size {
		return nil, bad
	}
	_, data, ok := bytes.Cut(b, []byte("window.servers = "))
	if !ok {
		return nil, bad
	}
	var rows []Server
	if json.NewDecoder(bytes.NewReader(data)).Decode(&rows) != nil || len(rows) > 1000 {
		return nil, bad
	}
	return validatedServers(rows)
}
func validatedServers(rows []Server) ([]Server, error) {
	seen := map[string]bool{}
	var result []Server
	for _, s := range rows {
		if seen[s.Address] || !PublicServer(s.Address) || !desk.CleanText(s.Map, 48) || !desk.CleanText(s.City, 64) || !desk.CleanText(s.Mode, 64) || !desk.CleanText(s.Region, 48) {
			continue
		}
		if !strings.HasPrefix(s.Map, "de_") && !strings.HasPrefix(s.Map, "cs_") {
			continue
		}
		seen[s.Address] = true
		result = append(result, s)
	}
	if len(result) == 0 {
		return nil, errors.New("Список пуст. Введите адрес сервера вручную")
	}
	return result, nil
}
