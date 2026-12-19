package desk

import (
	"bytes"
	"encoding/csv"
	"fmt"
	"strings"
	"time"
)

// CSV exports a UTF-8 ledger for Russian Excel installations. Never export
// credentials or login names. Force long IDs and formulas to be text.
func (s State) CSV() ([]byte, error) {
	var buf bytes.Buffer
	buf.WriteString("\ufeff")
	w := csv.NewWriter(&buf)
	w.Comma = ';'
	w.UseCRLF = true
	stamp := func(at int64) string {
		if at == 0 {
			return ""
		}
		return time.Unix(at, 0).Format(time.RFC3339)
	}
	safe := func(v string) string {
		if strings.ContainsAny(firstRune(strings.TrimSpace(v)), "=+-@＝＋－＠") {
			return "'" + v
		}
		return v
	}
	amount := func(a *int64) string {
		if a == nil {
			return ""
		}
		return fmt.Sprintf("%d,%02d", *a/100, *a%100)
	}
	_ = w.Write([]string{"Получено", "Аккаунт", "SteamID64", "Предмет", "Оценка, ₽", "Получено от продажи, ₽", "Продажа"})
	for _, h := range s.History {
		items := h.Items
		if len(items) == 0 {
			items = []Item{{Name: "Отметка без состава"}}
		}
		for _, p := range items {
			_ = w.Write([]string{stamp(h.At), safe(h.Alias), "'" + h.Account, safe(p.Name), amount(p.Price), amount(p.Sold), stamp(p.SoldAt)})
		}
	}
	w.Flush()
	return buf.Bytes(), w.Error()
}

func firstRune(s string) string {
	for _, ch := range s {
		return string(ch)
	}
	return ""
}
