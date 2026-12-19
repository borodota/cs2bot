package service

import (
	"fmt"
	"time"

	"github.com/borodota/cs2bot/internal/desk"
)

// Demo uses a separate in-memory ledger and never creates a host, network
// receiver, market client or secrets store. Prices here are fictional.
func Demo() *Service {
	now := time.Now()
	st := desk.New(now)
	st.Settings.AutoLaunch = false
	for i, name := range []string{"Север", "Зенит", "Сатурн", "Орбита", "Спектр"} {
		id := fmt.Sprint(desk.SteamBase + uint64(1000+i))
		st.Accounts = append(st.Accounts, desk.Account{ID: id, Name: name, XP: []int{3670, 1940, 0, 5000, 720}[i], Updated: now.Unix(), Enabled: i != 4})
	}
	st.Accounts[3].ReadyAt = now.Unix()
	x, y, net := int64(2350), int64(1700), int64(1400)
	st.History = []desk.Drop{{ID: 1, At: now.Unix(), Account: st.Accounts[2].ID, Alias: st.Accounts[2].Name, Items: []desk.Item{
		{Name: "Recoil Case", Price: &x}, {Name: "Kilowatt Case", Price: &y, Sold: &net, SoldAt: now.Unix()},
	}}}
	st.Sequence = 1
	st.AddLog(now.Unix(), "info", "Демонстрационные аккаунты и цены. Данные не сохраняются")
	return &Service{record: desk.Record{State: st}, now: time.Now, demo: true}
}
