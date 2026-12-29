import json
import os
from datetime import datetime, timezone, timedelta
import requests

OUNCE_TO_GRAM = 31.1034768
USD_TO_OMR = 0.3845
OMAN_TZ = timezone(timedelta(hours=4))
OUTPUT_FILE = "gold.json"

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "Mozilla/5.0"})


def usd_oz_to_21k_omr_gram(usd_per_oz: float) -> float:
    return round(((usd_per_oz / OUNCE_TO_GRAM) * (21 / 24)) * USD_TO_OMR, 3)


def fetch_xau_usd_biquote() -> tuple[float, str]:
    res = SESSION.get("https://biquote.io/api/XAUUSD", timeout=(4, 10))
    res.raise_for_status()
    price = float(res.json()["mid"])
    if not (500.0 <= price <= 20000.0):
        raise ValueError(f"Unexpected biquote price: {price}")
    return price, "biquote.io (XAUUSD)"


def fetch_gold_yahoo_chart() -> tuple[float, str]:
    url = "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?range=1d&interval=1m"
    res = SESSION.get(url, timeout=(4, 10))
    res.raise_for_status()
    closes = res.json()["chart"]["result"][0]["indicators"]["quote"][0]["close"]
    valid = [float(x) for x in closes if x is not None]
    if not valid:
        raise RuntimeError("Empty Yahoo Finance chart data")
    price = valid[-1]
    if not (500.0 <= price <= 20000.0):
        raise ValueError(f"Unexpected Yahoo price: {price}")
    return price, "Yahoo Finance (GC=F)"


def fetch_yesterday_close_21k_omr() -> float | None:
    try:
        url = "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?range=5d&interval=1d"
        res = SESSION.get(url, timeout=(5, 15))
        res.raise_for_status()
        closes = res.json()["chart"]["result"][0]["indicators"]["quote"][0]["close"]
        valid = [float(x) for x in closes if x is not None]
        if len(valid) >= 2:
            return usd_oz_to_21k_omr_gram(valid[-2])
    except Exception as exc:
        print(f"Yesterday close warning: {exc}")
    return None


def load_previous_data() -> dict:
    if not os.path.exists(OUTPUT_FILE):
        return {}
    try:
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def main() -> None:
    prev = load_previous_data()
    now_oman = datetime.now(OMAN_TZ)
    today_str = now_oman.strftime("%Y-%m-%d")
    time_str = now_oman.strftime("%H:%M")

    raw_history = prev.get("history", [])
    today_history = [
        p for p in raw_history
        if isinstance(p, dict) and p.get("date") == today_str and isinstance(p.get("price"), (int, float))
    ]

    errors = []
    usd_per_oz = None
    source = ""
    for fetcher in (fetch_xau_usd_biquote, fetch_gold_yahoo_chart):
        try:
            usd_per_oz, source = fetcher()
            break
        except Exception as exc:
            errors.append(f"{fetcher.__name__}: {exc}")
    if usd_per_oz is None:
        raise RuntimeError(" | ".join(errors))

    price_21k = usd_oz_to_21k_omr_gram(usd_per_oz)
    yesterday_21k = fetch_yesterday_close_21k_omr()
    if yesterday_21k is None:
        yesterday_21k = prev.get("yesterday_21k_omr")

    if yesterday_21k and yesterday_21k > 0:
        diff = round(price_21k - yesterday_21k, 3)
        pct = round((diff / yesterday_21k) * 100, 2)
        change_text = f"{diff:+.3f} OMR/g ({pct:+.2f}%)"
    else:
        diff = None
        pct = None
        change_text = "N/A"

    by_time = {p.get("time"): p for p in today_history if p.get("time")}
    by_time[time_str] = {"date": today_str, "time": time_str, "price": price_21k}
    history = [by_time[k] for k in sorted(by_time.keys())][-300:]

    payload = {
        "price_21k_omr": price_21k,
        "usd_per_oz": round(usd_per_oz, 2),
        "yesterday_21k_omr": yesterday_21k,
        "diff_omr": diff,
        "pct_change": pct,
        "change_text": change_text,
        "source": source,
        "updated_oman": now_oman.strftime("%Y-%m-%d %H:%M:%S GST"),
        "history": history,
    }

    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"Updated {OUTPUT_FILE}: {price_21k:.3f} OMR/g ({source})")


if __name__ == "__main__":
    main()
