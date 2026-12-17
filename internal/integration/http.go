package integration

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/borodota/cs2bot/internal/desk"
)

const priceURL = "https://steamcommunity.com/market/priceoverview/"
const telegramURL = "https://api.telegram.org"

func client() *http.Client {
	return &http.Client{Timeout: 9 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
}

type Quote struct {
	Price  int64 `json:"price"`
	At     int64 `json:"at"`
	Cached bool  `json:"cached"`
}
type Market struct {
	client *http.Client
	mu     sync.Mutex
	cache  map[string]Quote
	next   time.Time
}

func NewMarket() *Market { return &Market{client: client(), cache: make(map[string]Quote)} }

var rub = regexp.MustCompile(`^([0-9]{1,3}(?: [0-9]{3})+|[0-9]+)(?:[,.]([0-9]{1,2}))? *(?:руб\.?|₽|RUB|pуб\.)$`)

// Steam returns localized strings. Accept only clearly identified RUB
// prices. A USD or unmarked value must never be treated as rubles.
func ParseRUB(s string) (int64, error) {
	invalid := errors.New("Steam вернул цену не в рублях или в неизвестном формате")
	s = strings.Join(strings.Fields(s), " ")
	m := rub.FindStringSubmatch(s)
	if m == nil {
		return 0, invalid
	}
	whole, err := strconv.ParseInt(strings.ReplaceAll(m[1], " ", ""), 10, 64)
	if err != nil || whole > desk.MaxPrice/100 {
		return 0, invalid
	}
	frac, _ := strconv.ParseInt((m[2] + "00")[:2], 10, 64)
	n := whole*100 + frac
	if !desk.ValidMoney(&n) {
		return 0, invalid
	}
	return n, nil
}

func (m *Market) Lookup(ctx context.Context, name string) (Quote, error) {
	if !desk.CleanText(name, 160) {
		return Quote{}, errors.New("Введите точное название предмета")
	}
	m.mu.Lock()
	defer m.mu.Unlock()
	if quote, ok := m.cache[name]; ok && time.Since(time.Unix(quote.At, 0)) < 15*time.Minute {
		quote.Cached = true
		return quote, nil
	}
	if wait := time.Until(m.next); wait > 0 {
		if wait > 2*time.Second {
			return Quote{}, errors.New("Ограничение Steam. Попробуйте позже или укажите цену вручную")
		}
		select {
		case <-ctx.Done():
			return Quote{}, ctx.Err()
		case <-time.After(wait):
		}
	}
	m.next = time.Now().Add(1250 * time.Millisecond)
	endpoint := priceURL + "?appid=730&currency=5&market_hash_name=" + url.QueryEscape(name)
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, endpoint, nil)
	if err != nil {
		return Quote{}, errors.New("Не удалось сформировать запрос цены")
	}
	resp, err := m.client.Do(req)
	if err != nil {
		return Quote{}, errors.New("Торговая площадка недоступна. Сохраните цену вручную")
	}
	defer resp.Body.Close()
	if resp.StatusCode == 429 {
		delay, err := strconv.Atoi(resp.Header.Get("Retry-After"))
		if err != nil || delay < 60 {
			delay = 60
		}
		m.next = time.Now().Add(time.Duration(min(delay, 24*60*60)) * time.Second)
		return Quote{}, errors.New("Steam ограничил запросы цен. Повторите позже")
	}
	if resp.StatusCode != 200 {
		return Quote{}, fmt.Errorf("Steam Market недоступен (HTTP %d)", resp.StatusCode)
	}
	var p struct {
		Success bool   `json:"success"`
		Lowest  string `json:"lowest_price"`
	}
	b, e := io.ReadAll(io.LimitReader(resp.Body, 65537))
	if e != nil || len(b) > 65536 || json.Unmarshal(b, &p) != nil || !p.Success || p.Lowest == "" {
		return Quote{}, errors.New("Цена не найдена. Проверьте английское название, износ и цвет")
	}
	price, err := ParseRUB(p.Lowest)
	if err != nil {
		return Quote{}, err
	}
	quote := Quote{Price: price, At: time.Now().Unix()}
	if len(m.cache) >= 1024 {
		clear(m.cache)
	}
	m.cache[name] = quote
	return quote, nil
}

var tokenPattern = regexp.MustCompile(`^[0-9]{5,16}:[a-zA-Z0-9_-]{25,100}$`)

func ValidToken(token string) bool { return tokenPattern.MatchString(token) }
func Notify(ctx context.Context, token, chat, message string) error {
	return postMessage(ctx, client(), token, chat, message)
}

func postMessage(ctx context.Context, c *http.Client, token, chat, message string) error {
	if !ValidToken(token) {
		return errors.New("Проверьте токен Telegram-бота")
	}
	if id, err := strconv.ParseInt(chat, 10, 64); err != nil || id == 0 {
		return errors.New("Проверьте Chat ID")
	}
	values := url.Values{"chat_id": {chat}, "text": {message}, "disable_web_page_preview": {"true"}}
	req, err := http.NewRequestWithContext(ctx, "POST", telegramURL+"/bot"+token+"/sendMessage", strings.NewReader(values.Encode()))
	if err != nil {
		return errors.New("Ошибка запроса Telegram")
	}
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	resp, err := c.Do(req)
	// Never propagate an error from net/http here. It contains the bot URL.
	if err != nil {
		return errors.New("Нет ответа от Telegram. Проверьте сеть")
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("Telegram отклонил сообщение (HTTP %d). Проверьте токен, Chat ID и доступ бота", resp.StatusCode)
	}
	var r struct {
		OK bool `json:"ok"`
	}
	if json.NewDecoder(io.LimitReader(resp.Body, 65536)).Decode(&r) != nil || !r.OK {
		return errors.New("Telegram не подтвердил отправку сообщения")
	}
	return nil
}
