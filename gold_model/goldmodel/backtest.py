"""Simple honest backtester. Results are measured in R (1R = the amount risked per trade).

Rules: one trade at a time, entry at next candle open, SL and TP from ATR, spread cost
included, SL assumed first if both are hit in one candle, forced exit after `horizon` candles.
"""
import numpy as np
import pandas as pd


def simulate(df, signals, tp_atr, sl_atr, horizon, spread):
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    a = df["atr"].to_numpy()
    n = len(df)
    results, exit_idx = [], []
    i = 0
    while i < n - 2:
        s = signals[i]
        if s == 0 or np.isnan(a[i]) or a[i] <= 0:
            i += 1
            continue
        d = 1 if s == 1 else -1
        entry = o[i + 1]
        risk = sl_atr * a[i]
        tp = entry + d * tp_atr * a[i]
        sl = entry - d * risk
        r, j_exit = None, min(i + horizon, n - 1)
        for j in range(i + 1, min(i + 1 + horizon, n)):
            hit_sl = l[j] <= sl if d == 1 else h[j] >= sl
            hit_tp = h[j] >= tp if d == 1 else l[j] <= tp
            if hit_sl:
                r, j_exit = -1.0, j
                break
            if hit_tp:
                r, j_exit = tp_atr / sl_atr, j
                break
        if r is None:
            r = d * (c[j_exit] - entry) / risk
        r -= spread / risk
        results.append(r)
        exit_idx.append(j_exit)
        i = j_exit + 1
    return np.array(results), exit_idx


def stats(r):
    if len(r) == 0:
        return {"trades": 0, "win_rate": 0.0, "avg_win_R": 0.0, "avg_loss_R": 0.0,
                "expectancy_R": 0.0, "profit_factor": 0.0, "total_R": 0.0, "max_drawdown_R": 0.0}
    wins, losses = r[r > 0], r[r <= 0]
    cum = np.cumsum(r)
    dd = (np.maximum.accumulate(np.maximum(cum, 0)) - cum).max()
    pf = wins.sum() / abs(losses.sum()) if losses.sum() != 0 else float("inf")
    return {
        "trades": int(len(r)),
        "win_rate": round(float((r > 0).mean()), 3),
        "avg_win_R": round(float(wins.mean()) if len(wins) else 0.0, 3),
        "avg_loss_R": round(float(losses.mean()) if len(losses) else 0.0, 3),
        "expectancy_R": round(float(r.mean()), 3),
        "profit_factor": round(float(pf), 3),
        "total_R": round(float(r.sum()), 2),
        "max_drawdown_R": round(float(dd), 2),
    }


def baseline_signals(df):
    """Simple rule strategy the AI must beat: trade pullbacks in the direction of the trend."""
    buy = (df["dist_sma50"] > 0) & (df["rsi"] < 45) & (df["rsi"] > df["rsi"].shift(1))
    sell = (df["dist_sma50"] < 0) & (df["rsi"] > 55) & (df["rsi"] < df["rsi"].shift(1))
    return np.where(buy, 1, np.where(sell, 2, 0))


def bootstrap_ci(r, n_boot=2000, seed=0, alpha=0.05):
    """95% range for the average result per trade, and the chance that the true average is above zero."""
    if len(r) < 10:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    means = rng.choice(r, size=(n_boot, len(r)), replace=True).mean(axis=1)
    return float(np.percentile(means, 100 * alpha / 2)), float(np.percentile(means, 100 * (1 - alpha / 2))), float((means > 0).mean())
