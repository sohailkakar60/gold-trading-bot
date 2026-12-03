"""Download daily US dollar index (DX-Y.NYB) and 10-year yield (^TNX) from Yahoo Finance.
Research input for feature_set v2_macro. No extra libraries needed.

    python -m goldmodel.download_macro
"""
import json
import urllib.error
import urllib.parse
import urllib.request

import pandas as pd

from .config import ROOT
from .download_yahoo import CTX, URL


def parse_close(data):
    res = data["chart"]["result"][0]
    s = pd.Series(res["indicators"]["quote"][0]["close"],
                  index=pd.to_datetime(res["timestamp"], unit="s").normalize(), dtype=float)
    return s[~s.index.duplicated(keep="last")].dropna()


def fetch_close(symbol, rng="10y"):
    url = URL.format(sym=urllib.parse.quote(symbol), iv="1d", rng=rng)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30, context=CTX) as r:
        return parse_close(json.load(r))


def main():
    try:
        dxy, tnx = fetch_close("DX-Y.NYB"), fetch_close("^TNX")
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Yahoo returned HTTP {e.code}. Wait a few minutes and retry.")
    except Exception as e:
        raise SystemExit(f"Download failed: {e}")
    df = pd.concat({"dxy": dxy, "tnx": tnx}, axis=1).sort_index().ffill().dropna()
    df.index.name = "date"
    out = ROOT / "data" / "macro_daily.csv"
    df.reset_index().to_csv(out, index=False)
    print(f"Saved {len(df)} daily rows ({df.index[0].date()} to {df.index[-1].date()}) -> {out}")


if __name__ == "__main__":
    main()
