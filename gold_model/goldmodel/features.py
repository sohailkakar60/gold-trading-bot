"""Turns raw candles into the numbers (features) the model learns from."""
import numpy as np
import pandas as pd

V1 = [
    "rsi", "macd", "macd_signal", "macd_hist",
    "dist_sma20", "dist_sma50", "dist_sma200", "slope_sma50",
    "ret_1", "ret_4", "ret_12",
    "body", "upper_wick", "lower_wick", "range_atr", "atr_ratio",
    "dist_high20", "dist_low20", "vol_ratio",
    "hour_sin", "hour_cos", "dow",
]
# Phase 2: what a human trader also looks at: the 4-hour and daily trend, and trend strength
MTF = ["h4_rsi", "h4_dist_sma50", "h4_slope", "h4_ret6",
       "d1_rsi", "d1_dist_sma20", "d1_dist_sma50", "d1_atr_ratio", "d1_ret5", "adx"]
# Optional research inputs: US dollar index and 10-year yield (daily, previous day's close only)
MACRO = ["dxy_ret5", "dxy_dist_sma20", "tnx_level", "tnx_chg5"]

FEATURES = V1  # kept for older code
FEATURE_SETS = {"v1": V1, "v2": V1 + MTF, "v2_macro": V1 + MTF + MACRO}


def feature_list(name="v1"):
    if name not in FEATURE_SETS:
        raise SystemExit(f"Unknown feature_set '{name}'. Options: {list(FEATURE_SETS)}")
    return FEATURE_SETS[name]


def load_candles(path):
    """Read a candle CSV (columns: time or timestamps, open, high, low, close, volume)."""
    df = pd.read_csv(path)
    tcol = "timestamps" if "timestamps" in df.columns else "time"
    df[tcol] = pd.to_datetime(df[tcol])
    df = df.set_index(tcol).sort_index()
    df.index.name = "time"
    df = df[~df.index.duplicated(keep="last")]
    return normalize_candles(df)


def normalize_candles(df):
    """Accept candles from MT5 or CSV and return a clean frame: open/high/low/close/volume."""
    d = df.copy()
    if "time" in d.columns:
        d["time"] = pd.to_datetime(d["time"])
        d = d.set_index("time")
    if "timestamps" in d.columns:
        d["timestamps"] = pd.to_datetime(d["timestamps"])
        d = d.set_index("timestamps")
    d.index.name = "time"
    if "volume" not in d.columns:
        d["volume"] = d["tick_volume"] if "tick_volume" in d.columns else 0.0
    d = d[["open", "high", "low", "close", "volume"]].astype(float)
    return d.sort_index()


def rsi(close, n=14):
    delta = close.diff()
    up = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    down = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / down.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50)


def atr(df, n=14):
    prev = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def _true_range(df):
    prev = df["close"].shift()
    return pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()], axis=1).max(axis=1)


def adx(df, n=14):
    up, dn = df["high"].diff(), -df["low"].diff()
    plus = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    minus = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    atr_ = _true_range(df).ewm(alpha=1 / n, adjust=False).mean().replace(0, np.nan)
    pdi = 100 * plus.ewm(alpha=1 / n, adjust=False).mean() / atr_
    mdi = 100 * minus.ewm(alpha=1 / n, adjust=False).mean() / atr_
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean()


def _htf(df, rule, prefix):
    """Features from a higher timeframe. shift(1) means a bar is used only AFTER it has fully closed,
    so nothing from the future leaks into an H1 candle."""
    h = pd.DataFrame({
        "open": df["open"].resample(rule).first(), "high": df["high"].resample(rule).max(),
        "low": df["low"].resample(rule).min(), "close": df["close"].resample(rule).last(),
    }).dropna()
    a = atr(h, 14).replace(0, np.nan)
    c = h["close"]
    f = pd.DataFrame(index=h.index)
    f[f"{prefix}_rsi"] = rsi(c)
    if prefix == "h4":
        sma = c.rolling(50).mean()
        f["h4_dist_sma50"] = (c - sma) / a
        f["h4_slope"] = (sma - sma.shift(5)) / a
        f["h4_ret6"] = (c - c.shift(6)) / a
    else:
        f["d1_dist_sma20"] = (c - c.rolling(20).mean()) / a
        f["d1_dist_sma50"] = (c - c.rolling(50).mean()) / a
        f["d1_atr_ratio"] = a / a.rolling(60).mean()
        f["d1_ret5"] = (c - c.shift(5)) / a
    return f.shift(1).reindex(df.index, method="ffill")


def load_macro(path):
    """Daily dollar index and 10-year yield from data/macro_daily.csv (see download_macro.py)."""
    m = pd.read_csv(path, parse_dates=["date"]).set_index("date").sort_index()
    return m[["dxy", "tnx"]].astype(float)


def _macro_features(df, macro):
    m = pd.DataFrame(index=macro.index)
    m["dxy_ret5"] = macro["dxy"].pct_change(5)
    m["dxy_dist_sma20"] = macro["dxy"] / macro["dxy"].rolling(20).mean() - 1
    m["tnx_level"] = macro["tnx"]
    m["tnx_chg5"] = macro["tnx"].diff(5)
    m = m.shift(1)  # only the PREVIOUS day's close is known
    out = m.reindex(df.index.normalize(), method="ffill")
    out.index = df.index
    return out


def add_features(df, atr_period=14, macro=None):
    d = df.copy()
    c, o, h, l = d["close"], d["open"], d["high"], d["low"]
    d["atr"] = atr(d, atr_period)
    a = d["atr"].replace(0, np.nan)

    d["rsi"] = rsi(c)
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    d["macd"] = macd / a
    d["macd_signal"] = d["macd"].ewm(span=9, adjust=False).mean()
    d["macd_hist"] = d["macd"] - d["macd_signal"]

    for n in (20, 50, 200):
        d[f"dist_sma{n}"] = (c - c.rolling(n).mean()) / a
    d["slope_sma50"] = (c.rolling(50).mean() - c.rolling(50).mean().shift(5)) / a

    for k in (1, 4, 12):
        d[f"ret_{k}"] = (c - c.shift(k)) / a

    d["body"] = (c - o) / a
    d["upper_wick"] = (h - np.maximum(o, c)) / a
    d["lower_wick"] = (np.minimum(o, c) - l) / a
    d["range_atr"] = (h - l) / a
    d["atr_ratio"] = d["atr"] / d["atr"].rolling(100).mean()
    d["dist_high20"] = (h.rolling(20).max() - c) / a
    d["dist_low20"] = (c - l.rolling(20).min()) / a

    vmean = d["volume"].rolling(20).mean().replace(0, np.nan)
    d["vol_ratio"] = (d["volume"] / vmean).replace([np.inf, -np.inf], np.nan).fillna(1.0)

    hour = d.index.hour + d.index.minute / 60
    d["hour_sin"] = np.sin(2 * np.pi * hour / 24)
    d["hour_cos"] = np.cos(2 * np.pi * hour / 24)
    d["dow"] = d.index.day_of_week

    d = d.join(_htf(df, "4h", "h4")).join(_htf(df, "1D", "d1"))
    d["adx"] = adx(d)
    if macro is not None:
        d = d.join(_macro_features(df, macro))
    return d.replace([np.inf, -np.inf], np.nan)
