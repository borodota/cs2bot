// Command resources generates the Windows manifest, icon and version metadata.
package main

import (
	"github.com/tc-hib/winres"
	"github.com/tc-hib/winres/version"
	"image"
	"image/color"
	"log"
	"math"
	"os"
)

func must(err error) {
	if err != nil {
		log.Fatal(err)
	}
}
func main() {
	img := image.NewNRGBA(image.Rect(0, 0, 512, 512))
	for y := 0; y < 512; y++ {
		for x := 0; x < 512; x++ {
			a, b := math.Abs(float64(x)-255.5), math.Abs(float64(y)-255.5)
			if math.Hypot(max(0, a-147), max(0, b-147)) > 105 {
				continue
			}
			d := math.Hypot(a, b)
			c := color.NRGBA{186, 251, 83, 255}
			if d < 33 || d > 141 && d < 181 || d > 92 && d < 206 && min(a, b) < 17 {
				c = color.NRGBA{18, 30, 18, 255}
			}
			img.SetNRGBA(x, y, c)
		}
	}
	var rs winres.ResourceSet
	icon, err := winres.NewIconFromResizedImage(img, []int{256, 128, 64, 48, 32, 24, 16})
	must(err)
	must(rs.SetIcon(winres.ID(1), icon))
	var info version.Info
	info.FileVersion = [4]uint16{0, 3, 1, 0}
	info.ProductVersion = info.FileVersion
	info.Flags.Prerelease = true
	for _, lang := range []uint16{0x409, 0x419} {
		for k, v := range map[string]string{version.ProductName: "DropDesk", version.FileDescription: "DropDesk - CS2 Deathmatch", version.OriginalFilename: "DropDesk.exe", version.FileVersion: "0.3.1", version.ProductVersion: "0.3.1"} {
			info.Set(lang, k, v)
		}
	}
	rs.SetVersionInfo(info)
	rs.SetManifest(winres.AppManifest{Compatibility: winres.Win10AndAbove, ExecutionLevel: winres.AsInvoker, DPIAwareness: winres.DPIPerMonitorV2, LongPathAware: true, UseCommonControlsV6: true})
	f, err := os.Create("resources_windows_amd64.syso")
	must(err)
	must(rs.WriteObject(f, winres.ArchAMD64))
	must(f.Close())
}
