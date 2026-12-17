package integration

import (
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"

	"github.com/borodota/cs2bot/internal/desk"
)

// Valve KeyValues 1: the only files consumed are loginusers.vdf and
// libraryfolders.vdf. No account login, sessions or authentication stores.
type scanner struct {
	s string
	i int
}

func (v *scanner) next() (string, byte, error) {
	for v.i < len(v.s) {
		if v.s[v.i] <= ' ' {
			v.i++
			continue
		}
		if strings.HasPrefix(v.s[v.i:], "//") {
			for v.i < len(v.s) && v.s[v.i] != '\n' {
				v.i++
			}
			continue
		}
		switch c := v.s[v.i]; c {
		case '{', '}':
			v.i++
			return "", c, nil
		case '"':
			v.i++
			var b strings.Builder
			for v.i < len(v.s) {
				ch := v.s[v.i]
				v.i++
				if ch == '"' {
					return b.String(), 'v', nil
				}
				if ch == '\\' && v.i < len(v.s) && (v.s[v.i] == '\\' || v.s[v.i] == '"') {
					ch = v.s[v.i]
					v.i++
				}
				b.WriteByte(ch)
			}
			return "", 0, io.ErrUnexpectedEOF
		default:
			start := v.i
			for v.i < len(v.s) && v.s[v.i] > ' ' && !strings.ContainsRune("{}", rune(v.s[v.i])) {
				v.i++
			}
			return v.s[start:v.i], 'v', nil
		}
	}
	return "", 0, io.EOF
}

func (v *scanner) walk(path []string, visit func([]string, string, string)) error {
	if len(path) > 16 {
		return errors.New("Слишком глубокая вложенность VDF")
	}
	for {
		key, k, err := v.next()
		if err == io.EOF && len(path) == 0 {
			return nil
		}
		if err != nil {
			return err
		}
		if k == '}' && len(path) > 0 {
			return nil
		}
		if k != 'v' {
			return errors.New("Ожидалось имя поля VDF")
		}
		val, t, err := v.next()
		if err != nil {
			return err
		}
		if t == '{' {
			if err := v.walk(append(path, key), visit); err != nil {
				return err
			}
		} else if t == 'v' {
			visit(path, key, val)
		} else {
			return errors.New("Некорректное поле VDF")
		}
	}
}

func parseFile(p string, visit func([]string, string, string)) error {
	f, err := os.Open(p)
	if err != nil {
		return err
	}
	defer f.Close()
	b, err := io.ReadAll(io.LimitReader(f, 4<<20+1))
	if err != nil {
		return err
	}
	if len(b) > 4<<20 {
		return errors.New("Файл VDF больше 4 МБ")
	}
	v := scanner{s: strings.TrimPrefix(string(b), "\ufeff")}
	return v.walk(nil, visit)
}

func Profiles(dir string) ([]desk.Account, error) {
	if dir == "" {
		return nil, errors.New("Укажите папку Steam в настройках")
	}
	var list []desk.Account
	seen := map[string]bool{}
	err := parseFile(filepath.Join(dir, "config", "loginusers.vdf"), func(path []string, key, val string) {
		if len(path) != 2 || !strings.EqualFold(path[0], "users") || !desk.ValidID(path[1]) {
			return
		}
		id := path[1]
		if !seen[id] {
			list = append(list, desk.Account{ID: id, Name: "Steam " + id[len(id)-5:], Enabled: true})
			seen[id] = true
		}
		if strings.EqualFold(key, "PersonaName") && desk.CleanText(strings.TrimSpace(val), 64) {
			for i := range list {
				if list[i].ID == id {
					list[i].Name = strings.TrimSpace(val)
					break
				}
			}
		}
	})
	if err != nil {
		return nil, fmt.Errorf("Чтение config/loginusers.vdf — %w", err)
	}
	if len(list) == 0 {
		return nil, errors.New("Не найдены сохранённые профили. Войдите в Steam или добавьте SteamID64 вручную")
	}
	return list, nil
}

func FindGame(steam string) string {
	if steam == "" {
		return ""
	}
	roots := []string{steam}
	_ = parseFile(filepath.Join(steam, "steamapps", "libraryfolders.vdf"), func(path []string, k, v string) {
		if len(path) == 0 || !strings.EqualFold(path[0], "libraryfolders") {
			return
		}
		_, numErr := strconv.Atoi(k)
		if (len(path) == 2 && strings.EqualFold(k, "path") || len(path) == 1 && numErr == nil) && LocalRoot(v) && !slices.Contains(roots, v) {
			roots = append(roots, v)
		}
	})
	for _, root := range roots {
		p := filepath.Join(root, "steamapps", "common", "Counter-Strike Global Offensive")
		if IsGame(p) {
			return p
		}
	}
	return ""
}

// Do not probe a network share from a path supplied by another application.
func LocalRoot(dir string) bool {
	return filepath.IsAbs(dir) && !strings.HasPrefix(dir, `\\`) && !strings.HasPrefix(dir, "//")
}

func IsGame(p string) bool {
	if !LocalRoot(p) {
		return false
	}
	exe, err := os.Stat(filepath.Join(p, "game", "bin", "win64", "cs2.exe"))
	if err != nil || !exe.Mode().IsRegular() {
		return false
	}
	cfg, err := os.Stat(filepath.Join(p, "game", "csgo", "cfg"))
	return err == nil && cfg.IsDir()
}

func CSGODir(root string) string {
	if !IsGame(root) {
		return ""
	}
	return filepath.Join(root, "game", "csgo")
}

// SavedAccountName is used once for an optional cold launch of the Steam
// client. Never return this to the UI or persist it in the ledger.
func SavedAccountName(dir, id string) string {
	if !LocalRoot(dir) || !desk.ValidID(id) {
		return ""
	}
	var login string
	err := parseFile(filepath.Join(dir, "config", "loginusers.vdf"), func(path []string, key, value string) {
		if len(path) == 2 && strings.EqualFold(path[0], "users") && path[1] == id && strings.EqualFold(key, "accountname") {
			login = value
		}
	})
	if err != nil || len(login) < 2 || len(login) > 64 {
		return ""
	}
	for _, r := range login {
		if !(r >= 'a' && r <= 'z' || r >= 'A' && r <= 'Z' || r >= '0' && r <= '9' || r == '_') {
			return ""
		}
	}
	return login
}
