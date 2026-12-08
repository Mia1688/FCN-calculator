"""從富途牛牛網頁抓美股收盤價，寫入 prices.json。"""
import datetime, json, re, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "prices.json"
PRICE = re.compile(r'class="mg-r-8 price[^"]*"[^>]*>\s*([\d.,]+)')
RATIO = re.compile(r'class="mg-l-8 change-ratio"[^>]*>\s*([^<\s]+)')
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

tickers = [l.strip().upper() for l in (ROOT / "tickers.txt").read_text(encoding="utf-8").splitlines()
           if l.strip() and not l.startswith("#")]
try:
    old = json.loads(OUT.read_text(encoding="utf-8")).get("prices", {})
except Exception:
    old = {}

prices, ok = {}, 0
for t in tickers:
    url = f"https://www.futunn.com/hk/stock/{t}-US"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "zh-HK,zh;q=0.9"})
        resp = urllib.request.urlopen(req, timeout=30)
        html = resp.read().decode("utf-8", "ignore")
        m = PRICE.search(html)
        if not m and t == tickers[0]:
            i = html.find("price")
            print("DEBUG", resp.status, resp.geturl(), len(html), html[:300].replace("\n", " "))
            print("DEBUG2", re.findall(r'class="[^"]*price[^"]*"[^>]*>[^<]{0,40}', html)[:5])
        if not m:
            raise ValueError("price not found")
        c = RATIO.search(html)
        prices[t] = {"price": float(m.group(1).replace(",", "")), "change": c.group(1) if c else ""}
        ok += 1
    except Exception as e:
        print(f"{t}: {e}")
        if t in old:
            prices[t] = old[t]
    time.sleep(1)

now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
OUT.write_text(json.dumps({"updated": now.strftime("%Y/%m/%d %H:%M"), "source": "futunn.com",
                           "prices": prices}, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"updated {ok}/{len(tickers)}")
if ok == 0:
    raise SystemExit("沒有抓到任何股價")
