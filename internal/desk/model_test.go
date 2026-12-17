package desk

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const alpha = "76561198000000001"
const beta = "76561198000000002"
const gamma = "76561198000000003"

func money(n int64) *int64 { return &n }
func at() time.Time        { return time.Date(2026, 12, 16, 1, 0, 0, 0, time.UTC) }
func must(t *testing.T, err error) {
	t.Helper()
	if err != nil {
		t.Fatal(err)
	}
}

func TestQueueAcrossBoundary(t *testing.T) {
	now := at().In(time.FixedZone("MSK", 3*3600))
	s := New(now)
	if s.Week != now.Unix() {
		t.Fatal("UTC reset")
	}
	apply := func(op string, c Command) {
		t.Helper()
		c.Week = s.Week
		must(t, s.Apply(now, op, c))
		must(t, s.Validate())
	}
	for _, id := range []string{alpha, beta, gamma} {
		apply("add", Command{ID: id, Name: "Профиль " + id})
	}
	apply("mark", Command{ID: alpha, Confirm: true})
	apply("move", Command{ID: gamma, Position: 0})
	apply("start", Command{})
	if s.Run.Current != gamma {
		t.Fatal("order")
	}
	if s.Apply(now, "enable", Command{ID: gamma}) == nil {
		t.Fatal("disabled active")
	}
	apply("pause", Command{})
	apply("start", Command{})
	apply("skip", Command{ID: gamma})
	if s.Run.Current != beta {
		t.Fatal("claimed profile not skipped")
	}
	apply("progress", Command{ID: beta, XP: 5000})
	if s.Claimed(beta) || s.Account(beta).ReadyAt != 0 {
		t.Fatal("XP is not a claim")
	}
	apply("claim", Command{ID: beta, Items: []Item{{Name: "A", Price: money(525)}, {Name: "B"}}, Confirm: true})
	if s.Run.Mode != Done || s.Summary(true).Unknown != 1 {
		t.Fatal(s.Run, s.Summary(true))
	}
	apply("start", Command{})
	if s.Run.Current != gamma {
		t.Fatal("defer must expire")
	}
	apply("claim", Command{ID: gamma, Items: []Item{{Name: "Double", Price: money(0)}}, Both: true, Confirm: true})
	apply("start", Command{})
	if s.Run.Mode != Done {
		t.Fatal("expected done")
	}
	if s.Rollover(now.Add(7*24*time.Hour - time.Second)) {
		t.Fatal("early reset")
	}
	week := s.Week
	now = now.Add(7 * 24 * time.Hour)
	if !s.Rollover(now) {
		t.Fatal("reset missing")
	}
	if s.Apply(now, "mark", Command{ID: alpha, Week: week, Confirm: true}) == nil {
		t.Fatal("accepted stale claim")
	}
	apply("sale", Command{DropID: 2, Amount: money(440)})
	if n := s.Summary(true); n.Revenue != 440 || n.Drops != 0 || n.Pending != 3 {
		t.Fatal(n)
	}
	if s.Summary(false).Estimate != 525 {
		t.Fatal("wrong total")
	}
	apply("sale", Command{DropID: 2})
	if s.Summary(true).Revenue != 0 {
		t.Fatal("undo sale")
	}
	apply("undo", Command{DropID: 2, Confirm: true})
	if len(s.History) != 2 || s.Summary(false).Estimate != 0 {
		t.Fatal("undo failed")
	}
}

func TestBestPair(t *testing.T) {
	items := []Item{{Name: "A", Price: money(5)}, {Name: "B", Price: money(10)}, {Name: "C", Price: money(10)}, {Name: "D", Price: money(100)}}
	r, e := BestPair(items)
	must(t, e)
	if r != [2]int{3, 1} {
		t.Fatal(r)
	}
	for _, bad := range []*int64{nil, money(-1), money(MaxPrice + 1)} {
		items[2].Price = bad
		if _, e := BestPair(items); e == nil {
			t.Fatal("accepted unknown price")
		}
	}
}
func TestRecovery(t *testing.T) {
	file := filepath.Join(t.TempDir(), "state.json")
	db := Disk{Path: file}
	now := at()
	r, err := db.Load(now)
	must(t, err)
	must(t, r.State.Apply(now, "add", Command{ID: alpha, Name: "Аккаунт"}))
	must(t, r.State.Apply(now, "progress", Command{ID: alpha, Week: r.State.Week, XP: 1200}))
	must(t, r.State.Apply(now, "start", Command{}))
	r.TelegramCipher = "encrypted-v1"
	must(t, db.Save(r))
	db = Disk{Path: file}
	r, err = db.Load(now)
	must(t, err)
	if r.State.Run.Mode != Paused || r.State.Run.Current != alpha {
		t.Fatal(r.State.Run)
	}
	r.TelegramCipher = ""
	must(t, db.Save(r))
	backup, err := os.ReadFile(file + ".bak")
	must(t, err)
	if strings.Contains(string(backup), "encrypted-v1") {
		t.Fatal("old token retained")
	}
	must(t, os.WriteFile(file, []byte("{broken"), 0600))
	db = Disk{Path: file}
	r, err = db.Load(now)
	must(t, err)
	if r.State.Account(alpha).XP != 1200 || r.State.Run.Mode != Paused {
		t.Fatal("failed to restore")
	}
	if e := r.State.Validate(); e != nil {
		t.Fatal(e)
	}
}
func TestNoDataLossOnNewerSchema(t *testing.T) {
	f := filepath.Join(t.TempDir(), "state.json")
	db := &Disk{Path: f}
	r, e := db.Load(at())
	must(t, e)
	must(t, db.Save(r))
	newer := `{"state":{"version":200}}`
	must(t, os.WriteFile(f, []byte(newer), 0600))
	if _, e = db.Load(at()); e == nil {
		t.Fatal("accepted newer format")
	}
	got, _ := os.ReadFile(f)
	if string(got) != newer {
		t.Fatal("overwrote data")
	}
}
func TestSteamIdentityAndInput(t *testing.T) {
	for _, id := range []string{"", "1", "abcd", "76561197960265728", "76561202255233024", "7656119800000000A"} {
		if ValidID(id) {
			t.Fatal(id)
		}
	}
	for _, txt := range []string{"\u202eab", "a\nb", "", strings.Repeat("ё", 65)} {
		if CleanText(txt, 64) {
			t.Fatal(txt)
		}
	}
	if !ValidID(alpha) || !CleanText("Семён", 64) {
		t.Fatal("valid fields refused")
	}
}
