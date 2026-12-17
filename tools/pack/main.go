package main

import (
	"github.com/borodota/cs2bot/internal/practice"
	"log"
	"os"
)

func main() {
	if err := os.MkdirAll("downloads", 0755); err != nil {
		log.Fatal(err)
	}
	f, err := os.Create("downloads/Scout-local-DM.zip")
	if err != nil {
		log.Fatal(err)
	}
	if err = practice.WritePack(f); err != nil {
		log.Fatal(err)
	}
	if err = f.Close(); err != nil {
		log.Fatal(err)
	}
}
