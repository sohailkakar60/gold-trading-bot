"""Download ~2 years of HOURLY gold prices from Yahoo Finance. No MT5 and no extra libraries needed.

    python -m goldmodel.download_yahoo

Saves data/XAUUSD_H1.csv in the format the project reads.

Honest notes:
- Yahoo only gives about 730 days of hourly data, so you get roughly 10,000 candles. That is enough to
  get everything working, but too short to judge the model. Retrain on 3-5 years of broker data later.
- The symbol GC=F is gold FUTURES, which trades very close to spot gold (XAUUSD) but is not identical.
- This uses Yahoo's unofficial web API. If it fails with an HTTP error, wait a few minutes and retry.
"""
import argparse
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request

import pandas as pd

from .config import ROOT

try:  # use the certifi certificate list, which fixes CERTIFICATE_VERIFY_FAILED on many Macs
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:
    CTX = ssl.create_default_context()

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval={iv}&range={rng}&includePrePost=false"


def parse(data):
    res = data["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame({
        "timestamps": pd.to_datetime(res["timestamp"], unit="s"),  # UTC
        "open": q["open"], "high": q["high"], "low": q["low"], "close": q["close"],
        "volume": q["volume"],
    })
    df = df.dropna(subset=["open", "high", "low", "close"])
    df["volume"] = df["volume"].fillna(0)
    df = df.drop_duplicates("timestamps").sort_values("timestamps")
    return df.iloc[:-1]  # last candle may still be forming


def fetch(symbol="GC=F", interval="1h", rng="700d"):
    url = URL.format(sym=urllib.parse.quote(symbol), iv=interval, rng=rng)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30, context=CTX) as r:
        return parse(json.load(r))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="GC=F")
    ap.add_argument("--range", default="700d", help="Yahoo allows at most ~730d for hourly data")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    try:
        df = fetch(a.symbol, "1h", a.range)
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Yahoo returned HTTP {e.code}. Wait a few minutes and try again.")
    except Exception as e:
        hint = ("Run: pip install certifi   then try again." if "CERTIFICATE_VERIFY" in str(e)
                else "Check your internet connection.")
        raise SystemExit(f"Download failed: {e}. {hint}")
    out = a.out or str(ROOT / "data" / "XAUUSD_H1.csv")
    df.to_csv(out, index=False)
    print(f"Saved {len(df)} hourly candles ({df['timestamps'].iloc[0]} to {df['timestamps'].iloc[-1]}) -> {out}")
    if len(df) < 8000:
        print("WARNING: fewer candles than expected. Try again later.")


if __name__ == "__main__":
    main()
