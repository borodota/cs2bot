package practice

import (
	"bytes"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestRoundtrip(t *testing.T) {
	dir := t.TempDir()
	if err := os.Mkdir(filepath.Join(dir, "cfg"), 0755); err != nil {
		t.Fatal(err)
	}
	o := Default()
	for _, n := range []int{8, 8, 2, 14} {
		o.Bots = n
		o.Difficulty = n % 4
		if err := o.Apply(dir, false); err != nil {
			t.Fatal(err)
		}
		if b, d := Status(dir); b != n || d != o.Difficulty {
			t.Fatalf("Read back %d/%d", b, d)
		}
	}
	for _, f := range o.assets() {
		got, err := os.ReadFile(filepath.Join(dir, f.path))
		if err != nil || !bytes.Equal(got, f.data) {
			t.Fatal(f.path, err)
		}
	}
	if err := o.Apply(dir, true); err != nil {
		t.Fatal(err)
	}
	if err := o.Apply(dir, true); err != nil {
		t.Fatal(err)
	}
	if b, _ := Status(dir); b != 0 {
		t.Fatal("uninstall failed")
	}
}
func TestPreserveFiles(t *testing.T) {
	dir := t.TempDir()
	os.Mkdir(filepath.Join(dir, "cfg"), 0755)
	name := filepath.Join(dir, CustomCFG)
	if err := os.WriteFile(name, []byte("existing cfg"), 0600); err != nil {
		t.Fatal(err)
	}
	for _, remove := range []bool{false, true} {
		if err := Default().Apply(dir, remove); err == nil {
			t.Fatal("should refuse foreign file")
		}
		if b, _ := os.ReadFile(name); string(b) != "existing cfg" {
			t.Fatal("destroyed unrelated file")
		}
		if _, err := os.Stat(filepath.Join(dir, CustomTree)); !os.IsNotExist(err) {
			t.Fatal("unexpected partial install")
		}
	}
}
func TestNoUserCommands(t *testing.T) {
	for _, o := range []Options{{"x; quit", 6, 2}, {"de_mirage", 15, 3}, {"de_nuke", 3, -1}} {
		if _, e := o.LaunchArgs(); e == nil || o.Console() != "" {
			t.Fatal("accepted invalid option")
		}
	}
	o := Default()
	args, _ := o.LaunchArgs()
	if args[1] != "730" || !strings.Contains(strings.Join(args, " "), "+sv_lan 1 +map de_dust2") {
		t.Fatal(args)
	}
	for _, f := range o.assets() {
		for _, token := range []string{"sv_cheats", "connect ", "-insecure", "rcon", "autoexec"} {
			if strings.Contains(string(f.data), token) {
				t.Fatal(f.path, token)
			}
		}
	}
}
