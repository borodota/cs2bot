// Package platform contains the narrow OS interface used by the session
// monitor. It has no facility for reading game memory or controlling input.
package platform

type Processes struct {
	Steam   bool   `json:"steam"`
	ID      string `json:"id"`
	GamePID uint32 `json:"gamePID"`
	Hung    bool   `json:"hung"`
}

type Host interface {
	Processes() (Processes, error)
	SteamDir() string
	OpenSteam(game bool) error
	CloseGame(pid uint32, root string) error
	Protect(string) (string, error)
	Unprotect(string) (string, error)
}
