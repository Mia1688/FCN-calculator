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
                           "prices": prices}, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"updated {ok}/{len(tickers)}")
if ok == 0:
    raise SystemExit("沒有抓到任何股價")
