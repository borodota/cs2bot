package platform

// Thin Windows Runtime bridge for Windows.Media.Ocr. The input is a bounded
// grayscale bitmap supplied by the user. There is no screen capture, shell
// command, temporary screenshot file or network upload.
import (
	"encoding/base64"
	"errors"
	"fmt"
	"runtime"
	"syscall"
	"time"
	"unsafe"

	ole "github.com/go-ole/go-ole"
	"golang.org/x/sys/windows"
)

type object = ole.IInspectable

// WinRT interfaces start with the six IInspectable methods. IUnknown-only
// interfaces start with three. Use the interface-specific method index from
// the Windows SDK winmd, not the position on the projected runtime class.
//
//go:uintptrescapes
func invoke(p *object, slot int, args ...uintptr) error {
	if p == nil {
		return errors.New("Компонент распознавания Windows недоступен")
	}
	fn := *(*uintptr)(unsafe.Add(unsafe.Pointer(p.RawVTable), uintptr(slot)*unsafe.Sizeof(uintptr(0))))
	hr, _, _ := syscall.SyscallN(fn, append([]uintptr{uintptr(unsafe.Pointer(p))}, args...)...)
	runtime.KeepAlive(p)
	if int32(hr) < 0 {
		return fmt.Errorf("Windows OCR, код 0x%08X", uint32(hr))
	}
	return nil
}
func query(p *object, id string) (*object, error) {
	var q *object
	err := invoke(p, 0, uintptr(unsafe.Pointer(ole.NewGUID(id))), uintptr(unsafe.Pointer(&q)))
	return q, err
}

func makeBitmap(pixels []byte, w, h int) (*object, error) {
	bf, err := ole.RoGetActivationFactory("Windows.Storage.Streams.Buffer", ole.NewGUID("{71af914d-c10f-484b-bc50-14bc623b3a27}"))
	if err != nil {
		return nil, err
	}
	defer bf.Release()
	var buffer *object
	if err = invoke(bf, 6, uintptr(len(pixels)), uintptr(unsafe.Pointer(&buffer))); err != nil {
		return nil, err
	}
	defer buffer.Release()
	bytes, err := query(buffer, "{905a0fef-bc53-11df-8c49-001e4fc686da}") // IBufferByteAccess
	if err != nil {
		return nil, err
	}
	defer bytes.Release()
	var dst *byte
	if err = invoke(bytes, 3, uintptr(unsafe.Pointer(&dst))); err != nil {
		return nil, err
	}
	if dst == nil {
		return nil, errors.New("Буфер изображения недоступен")
	}
	copy(unsafe.Slice(dst, len(pixels)), pixels)
	if err = invoke(buffer, 8, uintptr(len(pixels))); err != nil {
		return nil, err
	} // Length
	factory, err := ole.RoGetActivationFactory("Windows.Graphics.Imaging.SoftwareBitmap", ole.NewGUID("{df0385db-672f-4a9d-806e-c2442f343e86}"))
	if err != nil {
		return nil, err
	}
	defer factory.Release()
	var bmp *object
	// ISoftwareBitmapStatics.CreateCopyFromBuffer, BitmapPixelFormat.Gray8.
	err = invoke(factory, 9, uintptr(unsafe.Pointer(buffer)), 62, uintptr(w), uintptr(h), uintptr(unsafe.Pointer(&bmp)))
	return bmp, err
}

func recognizer(lang string) (*object, error) {
	lf, err := ole.RoGetActivationFactory("Windows.Globalization.Language", ole.NewGUID("{9b0252ac-0c27-44f8-b792-9793fb66c63e}"))
	if err != nil {
		return nil, err
	}
	defer lf.Release()
	name, err := ole.NewHString(lang)
	if err != nil {
		return nil, err
	}
	defer ole.DeleteHString(name)
	var language *object
	if err = invoke(lf, 6, uintptr(name), uintptr(unsafe.Pointer(&language))); err != nil {
		return nil, err
	}
	defer language.Release()
	of, err := ole.RoGetActivationFactory("Windows.Media.Ocr.OcrEngine", ole.NewGUID("{5bffa85a-3384-3540-9940-699120d428a8}"))
	if err != nil {
		return nil, err
	}
	defer of.Release()
	var engine *object
	err = invoke(of, 9, uintptr(unsafe.Pointer(language)), uintptr(unsafe.Pointer(&engine)))
	if err != nil || engine == nil {
		return nil, errors.New("В Windows не установлен компонент распознавания текста для " + lang)
	}
	return engine, nil
}

func ReadScreenText(data string, w, h int, lang string) (string, error) {
	if w < 1 || h < 1 || w > 2560 || h > 2560 || len(data) > 9<<20 || (lang != "ru-RU" && lang != "en-US") {
		return "", errors.New("Нужен снимок не более 2560 × 2560 и язык ru-RU или en-US")
	}
	pixels, err := base64.StdEncoding.DecodeString(data)
	if err != nil || len(pixels) != w*h {
		return "", errors.New("Не удалось прочитать изображение")
	}
	defer clear(pixels)
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	base := windows.NewLazySystemDLL("combase.dll")
	hr, _, _ := base.NewProc("RoInitialize").Call(1) // MTA
	if int32(hr) < 0 {
		return "", errors.New("Не удалось инициализировать Windows Runtime для OCR")
	}
	defer base.NewProc("RoUninitialize").Call()
	engine, err := recognizer(lang)
	if err != nil {
		return "", err
	}
	defer engine.Release()
	bmp, err := makeBitmap(pixels, w, h)
	if err != nil {
		return "", err
	}
	defer bmp.Release()
	var op *object
	if err = invoke(engine, 6, uintptr(unsafe.Pointer(bmp)), uintptr(unsafe.Pointer(&op))); err != nil {
		return "", err
	}
	defer op.Release()
	info, err := query(op, "{00000036-0000-0000-C000-000000000046}") // IAsyncInfo
	if err != nil {
		return "", err
	}
	defer info.Release()
	deadline := time.Now().Add(14 * time.Second)
	for {
		var status int32
		if err = invoke(info, 7, uintptr(unsafe.Pointer(&status))); err != nil {
			return "", err
		}
		if status == 1 {
			break
		}
		if status != 0 {
			return "", errors.New("Windows не смогла распознать этот снимок")
		}
		if time.Now().After(deadline) {
			_ = invoke(info, 9)
			return "", errors.New("Истекло время распознавания")
		}
		time.Sleep(30 * time.Millisecond)
	}
	var result *object
	if err = invoke(op, 8, uintptr(unsafe.Pointer(&result))); err != nil {
		return "", err
	}
	defer result.Release()
	var text ole.HString
	if err = invoke(result, 8, uintptr(unsafe.Pointer(&text))); err != nil {
		return "", err
	}
	defer ole.DeleteHString(text)
	return text.String(), nil
}
