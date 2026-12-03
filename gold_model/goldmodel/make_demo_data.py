"""Creates FAKE gold-like candles, only to test that the pipeline runs without MT5.
Do NOT judge model quality on this data. Use real MT5 data for real results."""
import numpy as np
import pandas as pd

from .config import ROOT


def main(n=30000, seed=7):
    rng = np.random.default_rng(seed)
    vol = 0.0008 * np.exp(np.cumsum(rng.normal(0, 0.02, n)) * 0.2)
    ret = rng.normal(0.00002, 1, n) * vol
    close = 1800 * np.exp(np.cumsum(ret))
    open_ = np.r_[close[0], close[:-1]]
    spread_hl = np.abs(rng.normal(0, 1, n)) * vol * close * 0.7
    high = np.maximum(open_, close) + spread_hl
    low = np.minimum(open_, close) - spread_hl
    idx = pd.date_range("2021-01-01", periods=n, freq="h")
    df = pd.DataFrame({"timestamps": idx, "open": open_, "high": high, "low": low,
                       "close": close, "volume": rng.integers(100, 2000, n)})
    out = ROOT / "data" / "DEMO_XAUUSD_H1.csv"
    df.to_csv(out, index=False)
    print(f"Saved FAKE demo data -> {out}")


if __name__ == "__main__":
    main()
