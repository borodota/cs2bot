package practice

import (
	"archive/zip"
	"io"
)

// WritePack produces the same files as Apply, for hand-installation and
// review. No installer is needed to try the local CS2 bot.
func WritePack(out io.Writer) error {
	z := zip.NewWriter(out)
	for _, f := range Default().assets() {
		dst, err := z.Create("game/csgo/" + f.path)
		if err != nil {
			return err
		}
		if _, err = dst.Write(f.data); err != nil {
			return err
		}
	}
	return z.Close()
}
