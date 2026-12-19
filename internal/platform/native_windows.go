package platform

import (
	"encoding/base64"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"unsafe"

	"github.com/borodota/cs2bot/internal/desk"
	"github.com/borodota/cs2bot/internal/integration"
	"github.com/borodota/cs2bot/internal/practice"
	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
)

// The zero value always uses the registered Steam installation. Tests can
// point a host at a disposable HKCU subkey without changing the real one.
type Windows struct{ testKey string }

func (w Windows) steamKey() string {
	if w.testKey != "" {
		return w.testKey
	}
	return `Software\Valve\Steam`
}

var user32 = windows.NewLazySystemDLL("user32.dll")
var show = user32.NewProc("IsWindowVisible")
var hung = user32.NewProc("IsHungAppWindow")
var owner = user32.NewProc("GetWindow")
var post = user32.NewProc("PostMessageW")

func Lock(dir string) (func(), error) {
	if err := os.MkdirAll(dir, 0700); err != nil {
		return nil, err
	}
	name, err := windows.UTF16PtrFromString(filepath.Join(dir, "instance.lock"))
	if err != nil {
		return nil, err
	}
	handle, err := windows.CreateFile(name, windows.GENERIC_READ|windows.GENERIC_WRITE, 0, nil, windows.OPEN_ALWAYS, windows.FILE_ATTRIBUTE_NORMAL, 0)
	if errors.Is(err, windows.ERROR_SHARING_VIOLATION) {
		return nil, errors.New("DropDesk уже запущен. Переключитесь на него через Alt+Tab")
	}
	if err != nil {
		return nil, err
	}
	return func() { _ = windows.CloseHandle(handle) }, nil
}

func (w Windows) SteamDir() string {
	key, err := registry.OpenKey(registry.CURRENT_USER, w.steamKey(), registry.QUERY_VALUE)
	if err == nil {
		defer key.Close()
		dir, _, _ := key.GetStringValue("SteamPath")
		if integration.LocalRoot(dir) {
			return filepath.Clean(dir)
		}
	}
	if w.testKey != "" {
		return ""
	}
	dir := filepath.Join(os.Getenv("ProgramFiles(x86)"), "Steam")
	if !integration.LocalRoot(dir) {
		return ""
	}
	if _, err := os.Stat(filepath.Join(dir, "steam.exe")); err == nil {
		return dir
	}
	return ""
}

func (w Windows) activeSteamID(steamPIDs map[uint32]bool) string {
	k, err := registry.OpenKey(registry.CURRENT_USER, w.steamKey()+`\ActiveProcess`, registry.QUERY_VALUE)
	if err != nil {
		return ""
	}
	defer k.Close()
	pid, _, e := k.GetIntegerValue("pid")
	if e != nil || pid == 0 || pid > 4294967295 || !steamPIDs[uint32(pid)] {
		return ""
	}
	id, _, err := k.GetIntegerValue("ActiveUser")
	if err != nil || id == 0 || id > 4294967295 {
		return ""
	}
	return strconv.FormatUint(desk.SteamBase+id, 10)
}

type windowProbe struct {
	pid  uint32
	hwnd windows.HWND
	hung bool
}

var findWindow = windows.NewCallback(func(hwnd windows.HWND, p *windowProbe) uintptr {
	var pid uint32
	_, err := windows.GetWindowThreadProcessId(hwnd, &pid)
	if err != nil || pid != p.pid {
		return 1
	}
	if v, _, _ := show.Call(uintptr(hwnd)); v == 0 {
		return 1
	}
	if v, _, _ := owner.Call(uintptr(hwnd), 4); v != 0 {
		return 1
	}
	p.hwnd = hwnd
	if hung.Find() == nil {
		ok, _, _ := hung.Call(uintptr(hwnd))
		p.hung = ok != 0
	}
	return 0
})

func inspectWindow(pid uint32) windowProbe {
	probe := windowProbe{pid: pid}
	_ = windows.EnumWindows(findWindow, unsafe.Pointer(&probe))
	return probe
}
func (w Windows) Processes() (Processes, error) {
	var p Processes
	handle, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return p, err
	}
	defer windows.CloseHandle(handle)
	var entry windows.ProcessEntry32
	entry.Size = uint32(unsafe.Sizeof(entry))
	steam := map[uint32]bool{}
	for err = windows.Process32First(handle, &entry); err == nil; err = windows.Process32Next(handle, &entry) {
		switch strings.ToLower(windows.UTF16ToString(entry.ExeFile[:])) {
		case "steam.exe":
			steam[entry.ProcessID] = true
		case "cs2.exe":
			p.GamePID = entry.ProcessID
		}
	}
	if !errors.Is(err, windows.ERROR_NO_MORE_FILES) {
		return p, err
	}
	if p.Steam = len(steam) > 0; p.Steam {
		p.ID = w.activeSteamID(steam)
	}
	if p.GamePID != 0 {
		p.Hung = inspectWindow(p.GamePID).hung
	}
	return p, nil
}

func (Windows) OpenSteam(game bool) error {
	uri := "steam://open/library"
	if game {
		uri = "steam://rungameid/730"
	}
	verb, _ := windows.UTF16PtrFromString("open")
	target, _ := windows.UTF16PtrFromString(uri)
	if err := windows.ShellExecute(0, verb, target, nil, nil, windows.SW_SHOWNORMAL); err != nil {
		return fmt.Errorf("Не удалось открыть Steam — %w", err)
	}
	return nil
}

// Online and practice are deliberately separate. Only a fixed, validated
// argument list is handed to the registered Steam installation.
func (w Windows) StartOnline(target integration.Destination, expected string) error {
	if !desk.ValidID(expected) {
		return errors.New("Для запуска нужен проверенный профиль Steam")
	}
	args, err := target.LaunchArgs()
	if err != nil {
		return err
	}
	return w.launch(args, expected)
}

func (w Windows) StartPractice(options practice.Options, expected string) error {
	args, err := options.LaunchArgs()
	if err != nil {
		return err
	}
	return w.launch(args, expected)
}
func (w Windows) launch(args []string, expected string) error {
	state, err := w.Processes()
	if err != nil {
		return err
	}
	if expected != "" && (!state.Steam || state.ID != expected) {
		return errors.New("Steam сменил активный профиль. Запуск отменён")
	}
	if state.GamePID != 0 {
		return errors.New("CS2 уже открыта. Повторный запуск отменён")
	}
	dir := w.SteamDir()
	if dir == "" {
		return errors.New("Не найдена установка Steam. Запустите клиент вручную")
	}
	cmd := exec.Command(filepath.Join(dir, "steam.exe"), args...)
	cmd.Dir = dir
	if err := cmd.Start(); err != nil {
		return err
	}
	return cmd.Process.Release()
}

// Only request a normal WM_CLOSE from a responsive, visible top-level window
// whose executable matches the selected installation and the monitored PID.
func (Windows) CloseGame(pid uint32, root string) error {
	if !integration.IsGame(root) || pid == 0 {
		return errors.New("Сначала укажите папку запущенной CS2")
	}
	h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
	if err != nil {
		return err
	}
	defer windows.CloseHandle(h)
	name := make([]uint16, 32768)
	size := uint32(len(name))
	if err = windows.QueryFullProcessImageName(h, 0, &name[0], &size); err != nil {
		return err
	}
	if !strings.EqualFold(filepath.Clean(windows.UTF16ToString(name[:size])), filepath.Join(root, "game", "bin", "win64", "cs2.exe")) {
		return errors.New("Путь к запущенной игре не совпадает. Закройте её самостоятельно")
	}
	win := inspectWindow(pid)
	if win.hwnd == 0 || win.hung {
		return errors.New("Окно CS2 недоступно для штатного закрытия")
	}
	var actual uint32
	if _, e := windows.GetWindowThreadProcessId(win.hwnd, &actual); e != nil || actual != pid {
		return errors.New("Окно CS2 изменилось")
	}
	if ok, _, _ := post.Call(uintptr(win.hwnd), 0x10, 0, 0); ok == 0 {
		return errors.New("Windows не передала запрос на закрытие CS2")
	}
	return nil
}

func (Windows) Protect(token string) (string, error) {
	if token == "" {
		return "", nil
	}
	data := []byte(token)
	defer clear(data)
	in := windows.DataBlob{Size: uint32(len(data)), Data: &data[0]}
	var out windows.DataBlob
	err := windows.CryptProtectData(&in, nil, nil, 0, nil, windows.CRYPTPROTECT_UI_FORBIDDEN, &out)
	runtime.KeepAlive(data)
	if err != nil {
		return "", errors.New("Windows DPAPI не смогла защитить токен")
	}
	defer windows.LocalFree(windows.Handle(unsafe.Pointer(out.Data)))
	return base64.StdEncoding.EncodeToString(unsafe.Slice(out.Data, out.Size)), nil
}

func (Windows) Unprotect(cipher string) (string, error) {
	fail := errors.New("Не удалось расшифровать токен Telegram для текущего пользователя Windows. Укажите его повторно")
	data, err := base64.StdEncoding.DecodeString(cipher)
	if err != nil || len(data) == 0 {
		return "", fail
	}
	in := windows.DataBlob{Size: uint32(len(data)), Data: &data[0]}
	var out windows.DataBlob
	err = windows.CryptUnprotectData(&in, nil, nil, 0, nil, windows.CRYPTPROTECT_UI_FORBIDDEN, &out)
	runtime.KeepAlive(data)
	if err != nil {
		return "", fail
	}
	defer windows.LocalFree(windows.Handle(unsafe.Pointer(out.Data)))
	decrypted := unsafe.Slice(out.Data, out.Size)
	defer clear(decrypted)
	return string(decrypted), nil
}

var _ Host = Windows{}

// A username-only hint is best effort, never proof of authentication. Steam
// may ignore it or request credentials and Guard in its own interface.
func (w Windows) StartSteamFor(id string) error {
	p, e := w.Processes()
	if e != nil {
		return e
	}
	if p.Steam {
		return w.OpenSteam(false)
	}
	dir := w.SteamDir()
	user := integration.SavedAccountName(dir, id)
	if user == "" {
		return w.OpenSteam(false)
	}
	cmd := exec.Command(filepath.Join(dir, "steam.exe"), "-login", user)
	cmd.Dir = dir
	if cmd.Start() != nil {
		return w.OpenSteam(false)
	}
	return cmd.Process.Release()
}
