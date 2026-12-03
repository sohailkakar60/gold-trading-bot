"""Convert a candle file exported by the MT5 desktop app into the CSV this project reads.

In MT5 (Mac or Windows): View > Symbols > Bars tab > pick XAUUSD, timeframe H1, a date range,
click Request, then Export Bars. Then run:

    python -m goldmodel.convert_mt5_export "path/to/exported_file.csv"

Output: data/XAUUSD_H1.csv  (columns: timestamps, open, high, low, close, volume)
"""
import argparse

import pandas as pd

from .config import ROOT

NAMES = ["date", "time", "open", "high", "low", "close", "tickvol", "vol", "spread"]


def convert(src, dst=None):
    df = pd.read_csv(src, sep=None, engine="python")
    cols = [str(c).strip().strip("<>").lower().replace(" ", "_") for c in df.columns]
    if "open" not in cols:  # file has no header row: read again with our own names
        df = pd.read_csv(src, sep=None, engine="python", header=None)
        df = df.iloc[:, : len(NAMES)]
        df.columns = NAMES[: df.shape[1]]
    else:
        df.columns = cols

    if "date" in df.columns and "time" in df.columns:
        ts = pd.to_datetime(df["date"].astype(str) + " " + df["time"].astype(str), errors="coerce")
    else:
        tcol = next((c for c in ("date", "datetime", "timestamps", "time") if c in df.columns), None)
        if tcol is None:
            raise SystemExit(f"Cannot find a date/time column. Columns found: {list(df.columns)}")
        ts = pd.to_datetime(df[tcol], errors="coerce")

    vcol = next((c for c in ("tickvol", "tick_volume", "tick_vol", "vol", "volume") if c in df.columns), None)
    out = pd.DataFrame({
        "timestamps": ts,
        "open": pd.to_numeric(df["open"], errors="coerce"),
        "high": pd.to_numeric(df["high"], errors="coerce"),
        "low": pd.to_numeric(df["low"], errors="coerce"),
        "close": pd.to_numeric(df["close"], errors="coerce"),
        "volume": pd.to_numeric(df[vcol], errors="coerce") if vcol else 0.0,
    }).dropna(subset=["timestamps", "open", "high", "low", "close"])
    out = out.drop_duplicates("timestamps").sort_values("timestamps").iloc[:-1]  # last candle may still be forming
    if len(out) < 100:
        raise SystemExit("Fewer than 100 valid rows. Check that you exported the right file.")

    dst = dst or str(ROOT / "data" / "XAUUSD_H1.csv")
    out.to_csv(dst, index=False)
    print(f"Converted {len(out)} candles ({out['timestamps'].iloc[0]} to {out['timestamps'].iloc[-1]}) -> {dst}")
    if len(out) < 15000:
        print("WARNING: fewer than 15,000 candles. Load more history in MT5 (see README) before training.")
    return dst


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("src", help="file exported from MT5")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    convert(a.src, a.out)
