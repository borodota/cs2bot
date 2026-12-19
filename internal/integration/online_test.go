package integration

import (
	"context"
	"io"
	"net/http"
	"os"
	"strings"
	"testing"
)

func TestOnlineArguments(t *testing.T) {
	for _, test := range []struct {
		d    Destination
		want string
	}{
		{Destination{Kind: Official}, "-applaunch 730 +ui_playsettings_mode_official_v20 deathmatch"},
		{Destination{Kind: Official, Group: "mg_casualalpha"}, "-applaunch 730 +ui_playsettings_mode_official_v20 deathmatch +ui_playsettings_maps_official_deathmatch mg_casualalpha"},
		{Destination{Kind: Community, Address: "45.134.141.237:21337"}, "-applaunch 730 +connect 45.134.141.237:21337"},
	} {
		args, e := test.d.LaunchArgs()
		if e != nil || strings.Join(args, " ") != test.want {
			t.Fatal(args, e)
		}
	}
	for _, d := range []Destination{{}, {Kind: "practice"}, {Kind: Official, Address: "45.134.141.237:21337"}, {Kind: Official, Group: "mg_casualalpha;+exec"}, {Kind: Community, Group: "de_mirage", Address: "45.134.141.237:21337"}} {
		if _, e := d.LaunchArgs(); e == nil {
			t.Errorf("%v", d)
		}
	}
}
func TestRejectInvalidEndpoints(t *testing.T) {
	for _, ip := range []string{"", "localhost:27015", "10.0.0.2:27015", "172.16.0.1:27015", "127.0.0.1:27015", "169.254.169.254:3000", "192.168.10.11:27015", "0.0.0.0:27015", "192.0.2.1:27015", "203.0.113.1:27015", "240.1.1.1:12345", "[::1]:27015", "[::ffff:127.0.0.1]:27015", "104.128.48.8", "104.128.48.8:0", "104.128.48.8:65536", "104.128.48.8:080", "104.128.48.8:22", "104.128.48.8:27115 ;exec abc", "104.128.48.8:27115\n+quit", "104.128.48.8:27115?password=x"} {
		if PublicServer(ip) {
			t.Error("allowed", ip)
		}
	}
}
func TestPublicServerList(t *testing.T) {
	row := `{"gs_ip":"104.128.48.8:27115","gs_region":"North America","gs_location":"Chicago","gs_type":"Headshot only","gs_map":"de_mirage"}`
	data := `<script>window.servers = [` + row + "," + row + "," + strings.Replace(row, "104.128.48.8", "127.0.0.1", 1) + `]; some_other_stuff()</script>`
	rows, e := serverList(strings.NewReader(data))
	if e != nil || len(rows) != 1 || rows[0].City != "Chicago" {
		t.Error(rows, e)
	}
	for _, sample := range []string{"", strings.Repeat("x", 1<<20) + data, strings.ReplaceAll(data, "27115", "bad"), "window.servers = []", "window.servers = [notJSON]"} {
		if _, err := serverList(strings.NewReader(sample)); err == nil {
			t.Fatal("accepted invalid page")
		}
	}
}
func TestLiveDirectory(t *testing.T) {
	if os.Getenv("DROPDESK_LIVE_DIRECTORY") != "1" {
		t.Skip("requires explicit live check")
	}
	rows, e := NewDirectory().Servers(context.Background())
	if e != nil {
		t.Fatal(e)
	}
	for _, r := range rows {
		if _, e := (Destination{Kind: Community, Address: r.Address}).LaunchArgs(); e != nil {
			t.Fatal(e)
		}
	}
	fresh, humans := 0, 0
	for _, r := range rows {
		if r.Online != nil {
			fresh++
			if r.Online.Humans > 0 {
				humans++
			}
		}
	}
	t.Logf("listed %d, fresh %d, reporting humans %d", len(rows), fresh, humans)
}

const playerCards = `{"ok":true,"demo":false,"api_reachable":true,"stale":false,"cards":[
{"ip":"104.128.48.8:27115","region":"NA","city":"Chicago","map":"de_mirage","mode":"MultiCFG",
 "live":{"server_current_users":2,"server_current_bots":8,"server_total_shown_slots":22,"last_seen_timestamp":9999,"freshness":"fresh"}}]}`

func TestReportedOccupancy(t *testing.T) {
	rows, e := parseCards(strings.NewReader(playerCards), 10000)
	if e != nil || len(rows) != 1 || rows[0].Online == nil || *rows[0].Online != (Occupancy{Humans: 2, Bots: 8, Capacity: 22, Seen: 9999}) {
		t.Fatal(rows, e)
	}
	for _, replacement := range [][2]string{
		{`"stale":false`, `"stale":true`},
		{`"api_reachable":true`, `"api_reachable":false`},
		{`"fresh"`, `"old"`}, {"9999", "9800"}, {"9999", "10500"},
		{`"server_current_users":2`, `"server_current_users":null`},
		{`"server_current_bots":8`, `"server_current_bots":-1`},
	} {
		body := strings.Replace(playerCards, replacement[0], replacement[1], 1)
		rows, e = parseCards(strings.NewReader(body), 10000)
		if e != nil || len(rows) != 1 || rows[0].Online != nil {
			t.Errorf("%v returned %v %v", replacement, rows, e)
		}
	}
	for _, bad := range []string{"{", strings.Replace(playerCards, "104.128.48.8", "127.0.0.1", 1), strings.Replace(playerCards, `"demo":false`, `"demo":true`, 1)} {
		if _, e := parseCards(strings.NewReader(bad), 10000); e == nil {
			t.Fatal("unusable feed accepted")
		}
	}
}

func TestDirectoryRequest(t *testing.T) {
	d := NewDirectory()
	calls := 0
	d.client.Transport = transport(func(r *http.Request) (*http.Response, error) {
		calls++
		if r.URL.String() != cardsURL || r.Method != "GET" || r.Body != nil || len(r.Cookies()) != 0 || r.Header.Get("Authorization") != "" {
			t.Fatalf("unexpected request %v", r.URL)
		}
		return &http.Response{StatusCode: 200, Body: io.NopCloser(strings.NewReader(playerCards))}, nil
	})
	for i := 0; i < 2; i++ {
		rows, e := d.Servers(context.Background())
		if e != nil || len(rows) != 1 || rows[0].Online != nil {
			t.Fatalf("expected one address with stale counters suppressed %v %v", rows, e)
		}
	}
	if calls != 1 {
		t.Fatal("expected directory to use its 30-second cache")
	}
}
