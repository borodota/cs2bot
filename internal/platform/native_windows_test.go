package platform

import (
	"strings"
	"testing"
)

func TestNativeWindowsToken(t *testing.T) {
	const testValue = "dropdesk-cryptroundtrip-no-real-credentials"
	host := Windows{}
	cipher, err := host.Protect(testValue)
	if err != nil {
		t.Fatal(err)
	}
	if cipher == "" || strings.Contains(cipher, testValue) {
		t.Fatal("not protected")
	}
	actual, err := host.Unprotect(cipher)
	if err != nil || actual != testValue {
		t.Fatal("DPAPI roundtrip failed", err)
	}
	if _, err = host.Unprotect("not-base64"); err == nil {
		t.Fatal("accepted corrupt ciphertext")
	}
}
func TestWindowsLock(t *testing.T) {
	dir := t.TempDir()
	release, err := Lock(dir)
	if err != nil {
		t.Fatal(err)
	}
	if releaseAgain, e := Lock(dir); e == nil {
		releaseAgain()
		t.Fatal("unexpected second instance")
	}
	release()
	release, err = Lock(dir)
	if err != nil {
		t.Fatal(err)
	}
	release()
}
func TestProcessListing(t *testing.T) {
	if _, err := (Windows{}).Processes(); err != nil {
		t.Fatal(err)
	}
	if err := (Windows{}).CloseGame(0, ""); err == nil {
		t.Fatal("empty game path accepted")
	}
}
func TestInvalidInputNeverUsesRuntime(t *testing.T) {
	if _, err := ReadScreenText("", 512, 512, "en-US"); err == nil {
		t.Fatal("empty screenshot accepted")
	}
	if _, err := ReadScreenText("QQ==", 1, 1, "de-DE"); err == nil {
		t.Fatal("unknown locale accepted")
	}
}
