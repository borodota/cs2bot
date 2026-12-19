// Command preview is a localhost-only UI test harness. It never uses the
// desktop storage, Steam, native controls, credentials or external APIs.
package main

import (
	"io"
	"log"
	"net/http"
	"time"

	"github.com/borodota/cs2bot/internal/service"
)

func main() {
	const addr = "127.0.0.1:32921"
	api := service.Demo()
	mux := http.NewServeMux()
	mux.Handle("/", http.FileServer(http.Dir("web")))
	mux.HandleFunc("POST /demo/{action}", func(w http.ResponseWriter, r *http.Request) {
		if r.Host != addr || r.Header.Get("Origin") != "http://"+addr || r.Header.Get("Content-Type") != "application/json" {
			http.Error(w, "Forbidden", 403)
			return
		}
		b, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 32768))
		if err != nil {
			http.Error(w, "Bad input", 400)
			return
		}
		data, err := api.Call(r.PathValue("action"), string(b))
		if err != nil {
			http.Error(w, err.Error(), 400)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, data)
	})
	srv := http.Server{Addr: addr, Handler: mux, ReadHeaderTimeout: 4 * time.Second, ReadTimeout: 8 * time.Second, WriteTimeout: 12 * time.Second}
	log.Printf("Local demo http://%s", addr)
	log.Fatal(srv.ListenAndServe())
}
