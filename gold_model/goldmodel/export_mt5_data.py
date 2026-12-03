"""Export XAUUSD candles from MT5 to CSV (Windows only, MT5 terminal must be open and logged in).

    python -m goldmodel.export_mt5_data --symbol XAUUSD --tf H1 --bars 40000

In MT5: Tools > Options > Charts > set "Max bars in chart" to Unlimited, and open the chart once
so the broker history is downloaded. If you get fewer bars than expected, scroll the chart left.
"""
import argparse

import pandas as pd

from .config import ROOT

TF_NAMES = {"M15": "TIMEFRAME_M15", "M30": "TIMEFRAME_M30", "H1": "TIMEFRAME_H1",
            "H4": "TIMEFRAME_H4", "D1": "TIMEFRAME_D1"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="XAUUSD", help="exact symbol name at your broker (e.g. XAUUSD, GOLD, XAUUSD.m)")
    ap.add_argument("--tf", default="H1", choices=TF_NAMES)
    ap.add_argument("--bars", type=int, default=40000)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    import MetaTrader5 as mt5
    if not mt5.initialize():
        raise SystemExit(f"MT5 initialize failed: {mt5.last_error()}")
    mt5.symbol_select(args.symbol, True)
    rates = mt5.copy_rates_from_pos(args.symbol, getattr(mt5, TF_NAMES[args.tf]), 0, args.bars)
    mt5.shutdown()
    if rates is None or len(rates) == 0:
        raise SystemExit("No data returned. Check the symbol name and that the chart history is loaded.")

    df = pd.DataFrame(rates)
    df["timestamps"] = pd.to_datetime(df["time"], unit="s")
    df = df.rename(columns={"tick_volume": "volume"})[["timestamps", "open", "high", "low", "close", "volume"]]
    df = df.iloc[:-1]  # drop the candle that is still forming
    out = args.out or str(ROOT / "data" / f"{args.symbol}_{args.tf}.csv")
    df.to_csv(out, index=False)
    print(f"Saved {len(df)} candles ({df['timestamps'].iloc[0]} to {df['timestamps'].iloc[-1]}) -> {out}")


if __name__ == "__main__":
    main()
