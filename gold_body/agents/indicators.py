"""Two tiny helpers (ATR and average) used by the Filter Agent and the test signals."""
import pandas as pd


def atr_series(candles, period=14):
    """ATR = average size of recent candles (includes gaps between candles)."""
    prev_close = candles["close"].shift()
    ranges = pd.concat([
        candles["high"] - candles["low"],
        (candles["high"] - prev_close).abs(),
        (candles["low"] - prev_close).abs(),
    ], axis=1).max(axis=1)
    return ranges.rolling(period).mean()


def sma(values, period):
    """Simple moving average."""
    return values.rolling(period).mean()
