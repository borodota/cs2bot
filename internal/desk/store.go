package desk

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"time"
)

// Record is never serialized to the GUI. Only its State field may be sent.
type Record struct {
	State          State  `json:"state"`
	TelegramCipher string `json:"telegramProtected,omitempty"`
	GSIKey         string `json:"gsiKey"`
}

type Disk struct {
	Path string
	last []byte
}

func (d *Disk) Load(now time.Time) (Record, error) {
	read := func(name string) (Record, []byte, error) {
		var r Record
		info, err := os.Stat(name)
		if err != nil {
			return r, nil, err
		}
		if info.Size() > 64<<20 {
			return r, nil, errors.New("Файл данных больше 64 МБ")
		}
		b, err := os.ReadFile(name)
		if err != nil {
			return r, nil, err
		}
		if err = json.Unmarshal(b, &r); err != nil {
			return r, nil, err
		}
		if r.State.Version > Schema {
			return r, nil, errors.New("Требуется более новая версия DropDesk")
		}
		if err = r.State.Validate(); err != nil {
			return r, nil, err
		}
		if key, err := hex.DecodeString(r.GSIKey); err != nil || len(key) != 32 {
			return r, nil, errors.New("Повреждён ключ GSI")
		}
		return r, b, nil
	}
	r, current, err := read(d.Path)
	changed := false
	if err != nil {
		if r.State.Version > Schema {
			return Record{}, err
		}
		backup, raw, err2 := read(d.Path + ".bak")
		switch {
		case errors.Is(err, fs.ErrNotExist) && errors.Is(err2, fs.ErrNotExist):
			var key [32]byte
			rand.Read(key[:])
			r = Record{State: New(now), GSIKey: hex.EncodeToString(key[:])}
		case err2 == nil:
			// Retain a corrupt source file for manual recovery and preserve the
			// working backup if the next write fails.
			if !errors.Is(err, fs.ErrNotExist) {
				quarantine := d.Path + ".damaged-" + fmt.Sprint(now.UnixNano())
				if e := os.Rename(d.Path, quarantine); e != nil {
					return Record{}, e
				}
			}
			r, current = backup, raw
			r.State.AddLog(now.Unix(), "warn", "Основной файл недоступен. Данные восстановлены из резервной копии. Проверьте последние записи")
		default:
			return Record{}, fmt.Errorf("Не удалось открыть журнал или резервную копию. Сохраните оба файла перед восстановлением (%s) — %w", d.Path, err)
		}
		changed = true
	}
	d.last = current
	if r.State.Restore(now) || changed {
		if err := d.Save(r); err != nil {
			return Record{}, err
		}
	}
	return r, nil
}

func (d *Disk) Save(r Record) error {
	if err := r.State.Validate(); err != nil {
		return err
	}
	b, err := json.Marshal(r)
	if err != nil {
		return err
	}
	if len(b) > 64<<20 {
		return errors.New("Файл достиг лимита в 64 МБ. Экспортируйте историю и удалите старые записи")
	}
	if len(d.last) > 0 {
		prior := d.last
		var old Record
		if err := json.Unmarshal(prior, &old); err != nil {
			return err
		}
		if old.TelegramCipher != r.TelegramCipher {
			old.TelegramCipher = ""
			old.State.Settings.Telegram = false
			prior, err = json.Marshal(old)
			if err != nil {
				return err
			}
		}
		if err = AtomicWrite(d.Path+".bak", prior); err != nil {
			return fmt.Errorf("Резервная копия — %w", err)
		}
	}
	if err = AtomicWrite(d.Path, b); err != nil {
		return fmt.Errorf("Сохранение — %w", err)
	}
	d.last = b
	return nil
}

// AtomicWrite never truncates an existing file in place. The temporary file
// lives on the same volume, is flushed, closed and then renamed.
func AtomicWrite(name string, data []byte) error {
	dir := filepath.Dir(name)
	f, err := os.CreateTemp(dir, ".dropdesk-*.tmp")
	if err != nil {
		return err
	}
	temp := f.Name()
	defer os.Remove(temp)
	if _, err = f.Write(data); err == nil {
		err = f.Sync()
	}
	if e := f.Close(); err == nil {
		err = e
	}
	if err != nil {
		return err
	}
	return os.Rename(temp, name)
}
