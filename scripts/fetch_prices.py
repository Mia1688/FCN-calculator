"""抓美股最新收盤價，寫入 prices.json。

富途牛牛網頁會對伺服器端連線做機器人驗證，GitHub Actions 讀不到股價，
因此自動更新改用 Yahoo Finance（備援 Nasdaq）；頁面上每檔標的附富途連結供人工核對。
"""
import datetime, json, re, time, urllib.parse, urllib.request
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


TW = datetime.timezone(datetime.timedelta(hours=8))
FX_CCY = ("USD", "EUR", "JPY", "HKD", "GBP", "AUD", "CNY")
CBC_SET = "7232"  # 政府資料開放平臺：中央銀行「銀行間市場新臺幣對美元收盤匯率」（日資料 FTDOpenData_Day）
CBC_TRY = [  # 平臺查不到下載網址時，直接嘗試的央行網址
    "https://www.cbc.gov.tw/public/data/OpenData/外匯局/FTDOpenData015.csv",
]


def get_raw(url):
    url = urllib.parse.quote(url, safe=":/?=&%#")  # 央行網址含中文路徑（外匯局）
    req = urllib.request.Request(url, headers={"User-Agent": UA_B, "Accept": "application/json,text/csv,*/*"})
    raw = urllib.request.urlopen(req, timeout=30).read()
    for enc in ("utf-8-sig", "big5"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", "replace")


DATE_RE = re.compile(r"(\d{3,4})[-/.年]?(\d{1,2})[-/.月]?(\d{1,2})")


def to_date(s):
    s = str(s).strip()
    if s.isdigit() and len(s) in (7, 8):  # 1151208 或 20261208
        s = f"{s[:-4]}-{s[-4:-2]}-{s[-2:]}"
    m = DATE_RE.search(s)
    if not m:
        return None
    y, mo, d = int(m[1]), int(m[2]), int(m[3])
    if y < 1911:
        y += 1911  # 民國年
    try:
        return datetime.date(y, mo, d)
    except ValueError:
        return None


def pairs(obj):
    """從任意 JSON/CSV 結構找出 (日期, 新臺幣/美元匯率) 配對。"""
    out = []
    def rec(cells):
        d = next((x for x in (to_date(c) for c in cells) if x and 2000 < x.year < 2100), None)
        vals = []
        for c in cells:
            try:
                v = float(str(c).replace(",", ""))
            except ValueError:
                continue
            if 20 < v < 50:
                vals.append(v)
        if d and vals:
            out.append((d, vals[0]))
    def walk(o):
        if isinstance(o, dict):
            if any(isinstance(v, (str, int, float)) for v in o.values()):
                rec(list(o.values()))
            for v in o.values():
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(o, list):
            if o and all(not isinstance(x, (dict, list)) for x in o):
                rec(o)
            else:
                for v in o:
                    walk(v)
    walk(obj)
    return out


def parse_any(text):
    try:
        return pairs(json.loads(text))
    except ValueError:
        return pairs([[c.strip().strip('"') for c in line.split(",")] for line in text.splitlines()])


def cbc_urls():
    urls = []
    try:
        j = json.loads(get_raw(f"https://data.gov.tw/api/v2/rest/dataset/{CBC_SET}"))
        for d in (j.get("result") or j).get("distribution", []):
            u = d.get("resourceDownloadUrl") or d.get("downloadURL")
            if u:
                urls.append(u)
        print("data.gov.tw urls", urls)
    except Exception as e:
        print("data.gov.tw:", e)
    return urls + [u for u in CBC_TRY if u not in urls]


def fx_cbc():
    """中央銀行公布的新臺幣對美元銀行間收盤匯率（每營業日 16:00–17:00 公布）；
    其他幣別 = 央行美元收盤匯率 × 國際交叉匯率。"""
    best = None
    for u in cbc_urls():
        try:
            text = get_raw(u)
            ps = parse_any(text)
            if not ps:
                print("cbc no data:", u, repr(text[:200]))
                continue
            d, v = max(ps)
            if not best or d > best[0]:
                best = (d, v)
            if best[0] >= datetime.datetime.now(TW).date() - datetime.timedelta(days=7):
                break
        except Exception as e:
            print("cbc", u, e)
    if not best:
        raise ValueError("央行匯率抓取失敗")
    d, usd = best
    out = {"USD": {"rate": round(usd, 4)}}
    try:
        r = get_json("https://open.er-api.com/v6/latest/USD")["rates"]
        for c in FX_CCY[1:]:
            if c in r:
                out[c] = {"rate": round(usd / r[c], 4)}
    except Exception as e:
        print("cross:", e)
    return out, f"中央銀行 {d:%Y/%m/%d} 收盤"


def fx_er():
    r = get_json("https://open.er-api.com/v6/latest/USD")["rates"]
    return {c: {"rate": round(r["TWD"] / r[c], 4)} for c in FX_CCY if c in r}, "國際匯率（央行資料暫缺）"


try:
    old_fx = json.loads(OUT.read_text(encoding="utf-8")).get("fx", {})
except Exception:
    old_fx = {}
fx = {}
for fn in (fx_cbc, fx_er):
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
