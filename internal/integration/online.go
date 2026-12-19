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
	Address string `json:"gs_ip"`
	City    string `json:"gs_location"`
	Mode    string `json:"gs_type"`
	Map     string `json:"gs_map"`
	Region  string `json:"gs_region"`
}

// Read the public list on demand, never execute a page or probe game hosts.
// No cookies, Steam identifiers, credentials or search terms are sent.
func Servers(ctx context.Context) ([]Server, error) {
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
		return nil, bad
	}
	return result, nil
}
