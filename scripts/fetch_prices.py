"""抓美股最新收盤價，寫入 prices.json。

富途牛牛網頁會對伺服器端連線做機器人驗證，GitHub Actions 讀不到股價，
因此自動更新改用 Stooq 公開 CSV；頁面上每檔標的附富途連結供人工核對。
"""
import csv, datetime, io, json, time, urllib.request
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

prices, ok = {}, 0
for t in tickers:
    sym = t.replace(".", "-").lower() + ".us"
    url = f"https://stooq.com/q/l/?s={sym}&f=sd2t2ohlcv&h&e=csv"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        text = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")
        row = next(csv.DictReader(io.StringIO(text)))
        close = float(row["Close"])
        prices[t] = {"price": round(close, 4), "date": row.get("Date", "")}
        ok += 1
    except Exception as e:
        print(f"{t}: {e}")
        if t in old:
            prices[t] = old[t]
    time.sleep(0.5)

now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
OUT.write_text(json.dumps({"updated": now.strftime("%Y/%m/%d %H:%M"), "source": "stooq.com",
                           "prices": prices}, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"updated {ok}/{len(tickers)}")
if ok == 0:
    raise SystemExit("沒有抓到任何股價")
