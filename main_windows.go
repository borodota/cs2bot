package main

import (
	"context"
	"embed"
	"errors"
	"os"
	"path/filepath"

	"github.com/borodota/cs2bot/internal/practice"
	"github.com/wailsapp/wails/v2"
	"github.com/wailsapp/wails/v2/pkg/options"
	"github.com/wailsapp/wails/v2/pkg/options/assetserver"
	"github.com/wailsapp/wails/v2/pkg/options/windows"
	"github.com/wailsapp/wails/v2/pkg/runtime"
	sys "golang.org/x/sys/windows"
)

//go:embed all:web
var assets embed.FS

type App struct{ ctx context.Context }

func (a *App) startup(ctx context.Context) { a.ctx = ctx }

func (a *App) Practice(remove bool, bots, skill int) (bool, error) {
	root, err := runtime.OpenDirectoryDialog(a.ctx, runtime.OpenDialogOptions{Title: "Выберите папку Counter-Strike Global Offensive, содержащую game"})
	if root == "" || err != nil {
		return false, err
	}
	if _, err = os.Stat(filepath.Join(root, "game", "bin", "win64", "cs2.exe")); err != nil {
		return false, errors.New("Не найдена игра. Выберите папку с подпапкой game")
	}
	o := practice.Default()
	o.Bots = bots
	o.Difficulty = skill
	err = o.Apply(filepath.Join(root, "game", "csgo"), remove)
	return err == nil, err
}

func main() {
	a := &App{}
	err := wails.Run(&options.App{
		Title: "DropDesk · Полигон DM", Width: 1280, Height: 840, MinWidth: 920, MinHeight: 620,
		BackgroundColour: options.NewRGB(16, 19, 23),
		AssetServer:      &assetserver.Options{Assets: assets},
		OnStartup:        a.startup, Bind: []interface{}{a},
		Windows: &windows.Options{Theme: windows.Dark, WindowClassName: "DropDeskApp", DLLSearchPaths: windows.DLLSearchSystem32, WebviewUserDataPath: filepath.Join(os.Getenv("LOCALAPPDATA"), "DropDesk", "WebView2")},
	})
	if err != nil {
		msg, _ := sys.UTF16PtrFromString("Не удалось открыть приложение. Проверьте Microsoft Edge WebView2.\n" + err.Error())
		title, _ := sys.UTF16PtrFromString("DropDesk")
		sys.MessageBox(0, msg, title, sys.MB_ICONERROR)
	}
}
