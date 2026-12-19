package main

import (
	"context"
	"embed"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"sync"

	"github.com/borodota/cs2bot/internal/desk"
	"github.com/borodota/cs2bot/internal/integration"
	"github.com/borodota/cs2bot/internal/platform"
	"github.com/borodota/cs2bot/internal/practice"
	"github.com/borodota/cs2bot/internal/service"
	"github.com/wailsapp/wails/v2"
	"github.com/wailsapp/wails/v2/pkg/options"
	"github.com/wailsapp/wails/v2/pkg/options/assetserver"
	"github.com/wailsapp/wails/v2/pkg/options/windows"
	"github.com/wailsapp/wails/v2/pkg/runtime"
	sys "golang.org/x/sys/windows"
)

//go:embed all:web
var assets embed.FS

type App struct {
	ctx     context.Context
	service *service.Service
	mu      sync.Mutex
	demo    bool
}

func (a *App) startup(ctx context.Context)          { a.ctx = ctx }
func (a *App) Call(op, body string) (string, error) { return a.service.Call(op, body) }

func (a *App) ChooseDir(game bool) (string, error) {
	if a.demo {
		return "", errors.New("Деморежим не использует Steam")
	}
	title := "Выберите корневую папку Steam"
	if game {
		title = "Выберите папку Counter-Strike Global Offensive, содержащую game"
	}
	return runtime.OpenDirectoryDialog(a.ctx, runtime.OpenDialogOptions{Title: title})
}

func (a *App) Practice(remove bool, bots, skill int) (bool, error) {
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.demo {
		return false, errors.New("Установка в деморежиме отключена")
	}
	if a.service.Snapshot().Play.Active() {
		return false, errors.New("Сначала завершите запуск матча на вкладке «Аккаунты»")
	}
	p, err := (platform.Windows{}).Processes()
	if err != nil || p.GamePID != 0 {
		return false, errors.New("Перед изменением конфигурации закройте CS2")
	}
	root := a.service.Snapshot().Live.GameDir
	if !integration.IsGame(root) {
		root, err = a.ChooseDir(true)
		if root == "" || err != nil {
			return false, err
		}
	}
	if !integration.IsGame(root) {
		return false, errors.New("Не найдена игра. Выберите папку с подпапкой game")
	}
	o := practice.Default()
	o.Bots = bots
	o.Difficulty = skill
	err = o.Apply(integration.CSGODir(root), remove)
	if err != nil {
		a.service.Journal("error", err.Error())
		return false, err
	}
	if remove {
		a.service.Journal("info", "Удалена конфигурация локальной тренировки Scout")
	} else {
		a.service.Journal("ok", fmt.Sprintf("Установлен профиль Scout. Ботов — %d, сложность — %d", bots, skill))
	}
	_, _ = a.service.Call("scan", "{}")
	return true, nil
}

func (a *App) LaunchPractice(mapName string) error {
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.demo {
		return errors.New("Деморежим не запускает Steam")
	}
	state := a.service.Snapshot()
	if state.Play.Active() {
		return errors.New("Сначала завершите запуск матча на вкладке «Аккаунты»")
	}
	if state.Run.Mode == desk.Running {
		return errors.New("Остановите очередь аккаунтов перед тренировкой")
	}
	dir := integration.CSGODir(state.Live.GameDir)
	bots, skill := practice.Status(dir)
	if bots == 0 {
		return errors.New("Установите Scout в выбранный каталог CS2 или используйте команды из инструкции")
	}
	opts := practice.Options{Map: mapName, Bots: bots, Difficulty: skill}
	err := (platform.Windows{}).StartPractice(opts, "")
	if err == nil {
		a.service.Journal("info", "Передан запрос на запуск локальной карты "+mapName)
	} else {
		a.service.Journal("warn", err.Error())
	}
	return err
}

func (a *App) OCR(data string, width, height int, lang string) (string, error) {
	a.mu.Lock()
	defer a.mu.Unlock()
	return platform.ReadScreenText(data, width, height, lang)
}

func (a *App) OpenDemo() error {
	if a.demo {
		return errors.New("Деморежим уже открыт")
	}
	self, err := os.Executable()
	if err != nil {
		return err
	}
	cmd := exec.Command(self, "--demo")
	if err = cmd.Start(); err != nil {
		return err
	}
	return cmd.Process.Release()
}

func (a *App) Export() (bool, error) {
	a.mu.Lock()
	defer a.mu.Unlock()
	snap := a.service.Snapshot()
	content, err := snap.State.CSV()
	if err != nil {
		return false, err
	}
	name, err := runtime.SaveFileDialog(a.ctx, runtime.SaveDialogOptions{
		Title: "Сохранить историю предметов", DefaultFilename: "DropDesk.csv",
		Filters: []runtime.FileFilter{{DisplayName: "Таблица CSV", Pattern: "*.csv"}},
	})
	if err != nil || name == "" {
		return false, err
	}
	if !strings.EqualFold(filepath.Ext(name), ".csv") {
		return false, errors.New("Укажите расширение .csv")
	}
	err = desk.AtomicWrite(name, content)
	return err == nil, err
}

func start() error {
	dir := filepath.Join(os.Getenv("LOCALAPPDATA"), "DropDesk")
	if !filepath.IsAbs(dir) {
		return errors.New("Не определена папка LOCALAPPDATA")
	}
	a := &App{demo: slices.Contains(os.Args[1:], "--demo")}
	title := "DropDesk · CS2"
	if a.demo {
		dir = filepath.Join(dir, "Demo")
		title += " · ДЕМО"
	}
	unlock, err := platform.Lock(dir)
	if err != nil {
		return err
	}
	defer unlock()
	if a.demo {
		a.service = service.Demo()
	} else {
		a.service, err = service.New(&desk.Disk{Path: filepath.Join(dir, "state.json")}, platform.Windows{})
		if err != nil {
			return err
		}
	}
	defer a.service.Close()
	cfg := &options.App{
		Title: title, Width: 1280, Height: 840, MinWidth: 920, MinHeight: 620,
		BackgroundColour: options.NewRGB(16, 19, 23),
		AssetServer:      &assetserver.Options{Assets: assets},
		OnStartup:        a.startup, Bind: []interface{}{a},
		Windows: &windows.Options{Theme: windows.Dark, WindowClassName: "DropDeskApp", DLLSearchPaths: windows.DLLSearchSystem32, WebviewUserDataPath: filepath.Join(dir, "WebView2")},
	}
	if err = wails.Run(cfg); err != nil {
		return fmt.Errorf("Проверьте Microsoft Edge WebView2 Runtime. %w", err)
	}
	return nil
}

func main() {
	if err := start(); err != nil {
		msg, _ := sys.UTF16PtrFromString(err.Error())
		title, _ := sys.UTF16PtrFromString("DropDesk")
		sys.MessageBox(0, msg, title, sys.MB_ICONERROR)
		os.Exit(1)
	}
}
