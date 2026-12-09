"""抓美股最新收盤價，寫入 prices.json。

富途牛牛網頁會對伺服器端連線做機器人驗證，GitHub Actions 讀不到股價，
因此自動更新改用 Yahoo Finance（備援 Nasdaq）；頁面上每檔標的附富途連結供人工核對。
"""
import datetime, json, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "prices.json"
UA = "Mozilla/5.0 (compatible; fcn-calculator/1.0)"

tickers = [l.strip().upper() for l in (ROOT / "tickers.txt").read_text(encoding="utf-8").splitlines()
           if l.strip() and not l.startswith("#")]
try:
    old = json.loads(OUT.read_text(encoding="utf-8")).get("prices", {})
except Exception:
    old = {}

UA_B = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA_B, "Accept": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8"))


def yahoo(t):
    j = get_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{t.replace('.', '-')}?range=5d&interval=1d")
    m = j["chart"]["result"][0]["meta"]
    d = datetime.datetime.fromtimestamp(m["regularMarketTime"], datetime.timezone.utc).strftime("%Y-%m-%d")
    return float(m["regularMarketPrice"]), d


def nasdaq(t):
    j = get_json(f"https://api.nasdaq.com/api/quote/{t}/info?assetclass=stocks")
    p = j["data"]["primaryData"]["lastSalePrice"].replace("$", "").replace(",", "")
    return float(p), j["data"]["primaryData"].get("lastTradeTimestamp", "")


def fx_bot():
    """台灣銀行牌告匯率 CSV：取即期買入/賣出的中價（1 外幣 = ? 台幣）。"""
    req = urllib.request.Request("https://rate.bot.com.tw/xrt/flcsv/0/day", headers={"User-Agent": UA_B})
    raw = urllib.request.urlopen(req, timeout=30).read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("big5", "replace")
    out = {}
    for line in text.splitlines():
        r = [c.strip().strip('"').strip() for c in line.split(",")]
        ccy = r[0][:3].upper() if r else ""
        if len(r) < 15 or ccy not in FX_CCY:
            continue
        i = r.index("本行賣出") if "本行賣出" in r else 11
        try:
            buy, sell = float(r[3]), float(r[i + 2])
        except ValueError:
            continue
        if buy > 0 and sell > 0:
            out[ccy] = {"rate": round((buy + sell) / 2, 4), "buy": buy, "sell": sell}
    if "USD" not in out:
        raise ValueError("no USD; head=" + repr(text[:300]))
    return out, "台灣銀行即期中價"


def fx_taifex():
    """臺灣期貨交易所 OpenAPI 每日外幣參考匯率（台銀網站會對伺服器端連線做機器人驗證，故不用）。"""
    j = get_json("https://openapi.taifex.com.tw/v1/DailyForeignExchangeRates")
    row = sorted(j, key=lambda r: str(r.get("Date", "")))[-1]
    f = lambda k: float(str(row[k]).replace(",", ""))
    usd = f("USD/NTD")
    out = {"USD": {"rate": round(usd, 4)}}
    for c, k, inv in (("EUR", "EUR/USD", 0), ("JPY", "USD/JPY", 1), ("HKD", "USD/HKD", 1),
                      ("GBP", "GBP/USD", 0), ("AUD", "AUD/USD", 0), ("CNY", "RMB/NTD", 2)):
        try:
            v = f(k)
            out[c] = {"rate": round(v if inv == 2 else (usd / v if inv else usd * v), 4)}
        except Exception:
            pass
    return out, f"臺灣期貨交易所 {row.get('Date', '')}"


def fx_er():
    j = get_json("https://open.er-api.com/v6/latest/USD")
    r = j["rates"]
    return {c: {"rate": round(r["TWD"] / r[c], 4)} for c in FX_CCY if c in r}, "ExchangeRate-API（國際匯率）"


FX_CCY = ("USD", "EUR", "JPY", "HKD", "GBP", "AUD", "CNY")
try:
    old_fx = json.loads(OUT.read_text(encoding="utf-8")).get("fx", {})
except Exception:
    old_fx = {}
fx = {}
for fn in (fx_taifex, fx_bot, fx_er):
    try:
        rates, src = fn()
        fx = {"source": src, "time": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime("%Y/%m/%d %H:%M"),
              "rates": rates}
        break
    except Exception as e:
        print(f"fx {fn.__name__}: {e}")
else:
    fx = old_fx
print("fx", fx.get("source"), fx.get("rates", {}).get("USD"))

prices, ok, used = {}, 0, {}
for t in tickers:
    for name, fn in (("yahoo", yahoo), ("nasdaq", nasdaq)):
        try:
            price, date = fn(t)
            prices[t] = {"price": round(price, 4), "date": date}
            ok += 1
            used[name] = used.get(name, 0) + 1
            break
        except Exception as e:
            print(f"{t} {name}: {e}")
    else:
        if t in old:
            prices[t] = old[t]
    time.sleep(0.5)
print("sources", used)

now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
OUT.write_text(json.dumps({"updated": now.strftime("%Y/%m/%d %H:%M"), "source": "/".join(used) or "none",
                           "fx": fx, "prices": prices}, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"updated {ok}/{len(tickers)}")
if ok == 0:
    raise SystemExit("沒有抓到任何股價")
