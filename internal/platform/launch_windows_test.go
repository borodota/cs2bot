package platform

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/borodota/cs2bot/internal/desk"
	"github.com/borodota/cs2bot/internal/integration"
	"golang.org/x/sys/windows/registry"
)

// Only in a test executable. The child records exactly the arguments Windows
// gave it and never connects to Steam or any game server.
func TestMain(m *testing.M) {
	exe, err := os.Executable()
	dir := os.Getenv("DROPDESK_TEST_CHILD")
	if err == nil && dir != "" && strings.EqualFold(exe, filepath.Join(dir, "steam.exe")) {
		if len(os.Args) == 2 && os.Args[1] == "--fixture" {
			until := time.Now().Add(25 * time.Second)
			for time.Now().Before(until) {
				if _, e := os.Stat(filepath.Join(dir, "finish")); e == nil {
					return
				}
				time.Sleep(time.Millisecond * 25)
			}
			os.Exit(3)
		}
		file := filepath.Join(dir, "args")
		if len(os.Args) > 1 && os.Args[1] == "-login" {
			file += "-login"
		}
		if err := os.WriteFile(file+".tmp", []byte(strings.Join(os.Args[1:], "\n")), 0600); err != nil {
			os.Exit(4)
		}
		if err := os.Rename(file+".tmp", file); err != nil {
			os.Exit(5)
		}
		return
	}
	os.Exit(m.Run())
}

func TestWindowsLaunchBoundary(t *testing.T) {
	if os.Getenv("DROPDESK_TEST_LAUNCHER") != "1" {
		t.Skip("opt in only in an isolated test environment")
	}
	if p, e := (Windows{}).Processes(); e != nil || p.Steam || p.GamePID != 0 {
		t.Skip("requires clean desktop without Steam or games")
	}
	keyName := fmt.Sprintf(`Software\DropDesk-LauncherTest-%d-%d`, os.Getpid(), time.Now().UnixNano())
	w := Windows{testKey: keyName}
	key, exists, err := registry.CreateKey(registry.CURRENT_USER, keyName, registry.ALL_ACCESS)
	if err != nil || exists {
		t.Fatal(err)
	}
	defer registry.DeleteKey(registry.CURRENT_USER, keyName)
	defer key.Close()
	active, _, err := registry.CreateKey(key, "ActiveProcess", registry.ALL_ACCESS)
	if err != nil {
		t.Fatal(err)
	}
	defer registry.DeleteKey(key, "ActiveProcess")
	defer active.Close()
	dir := filepath.Join(t.TempDir(), "Стенд запуска")
	if err = os.MkdirAll(filepath.Join(dir, "config"), 0700); err != nil {
		t.Fatal(err)
	}
	if err = key.SetStringValue("SteamPath", dir); err != nil {
		t.Fatal(err)
	}
	t.Setenv("DROPDESK_TEST_CHILD", dir)
	exe, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	bin, err := os.ReadFile(exe)
	if err != nil {
		t.Fatal(err)
	}
	child := filepath.Join(dir, "steam.exe")
	if err = os.WriteFile(child, bin, 0700); err != nil {
		t.Fatal(err)
	}
	id := fmt.Sprint(desk.SteamBase + 100)
	name := filepath.Join(dir, "config", "loginusers.vdf")
	data := fmt.Sprintf(`"users"{"%s"{"AccountName" "fixture_user" "PersonaName" "Fixture"}}`, id)
	if err = os.WriteFile(name, []byte(data), 0600); err != nil {
		t.Fatal(err)
	}
	if w.SteamDir() != dir || integration.SavedAccountName(dir, id) != "fixture_user" {
		t.Fatal("invalid fixture")
	}
	read := func(file, expected string) {
		t.Helper()
		path := filepath.Join(dir, file)
		for end := time.Now().Add(time.Second * 4); time.Now().Before(end); {
			got, e := os.ReadFile(path)
			if e == nil {
				if string(got) != expected {
					t.Fatalf("got %q expected %q", got, expected)
				}
				if e = os.Remove(path); e != nil {
					t.Fatal(e)
				}
				return
			}
			time.Sleep(25 * time.Millisecond)
		}
		t.Fatalf("no response from local test child: %s", file)
	}
	if err = w.StartSteamFor(id); err != nil {
		t.Fatal(err)
	}
	read("args-login", "-login\nfixture_user")
	holder := exec.Command(child, "--fixture")
	if err = holder.Start(); err != nil {
		t.Fatal(err)
	}
	defer func() {
		_ = os.WriteFile(filepath.Join(dir, "finish"), nil, 0600)
		if e := holder.Wait(); e != nil {
			t.Error(e)
		}
	}()
	if err = active.SetDWordValue("ActiveUser", 100); err != nil {
		t.Fatal(err)
	}
	target := integration.Destination{Kind: integration.Official, Group: "mg_casualalpha"}
	if w.StartOnline(target, id) == nil {
		t.Fatal("missing Steam pid accepted")
	}
	if err = active.SetDWordValue("pid", uint32(holder.Process.Pid)); err != nil {
		t.Fatal(err)
	}
	if p, e := w.Processes(); e != nil || p.ID != id {
		t.Fatal(p, e)
	}
	if w.StartOnline(target, fmt.Sprint(desk.SteamBase+101)) == nil {
		t.Fatal("different account accepted")
	}
	if err = w.StartOnline(target, id); err != nil {
		t.Fatal(err)
	}
	read("args", "-applaunch\n730\n+ui_playsettings_mode_official_v20\ndeathmatch\n+ui_playsettings_maps_official_deathmatch\nmg_casualalpha")
	if err = w.StartOnline(integration.Destination{Kind: integration.Community, Address: "104.128.48.8:27115"}, id); err != nil {
		t.Fatal(err)
	}
	read("args", "-applaunch\n730\n+connect\n104.128.48.8:27115")
}
