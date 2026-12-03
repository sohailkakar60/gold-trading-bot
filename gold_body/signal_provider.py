"""Gives the bot ONE function: candles in, signal out.

signal_source: model     -> uses Member 1's AI model (from goldmodel import get_signal)
signal_source: test_buy  -> always BUY   (demo only, for testing)
signal_source: test_sell -> always SELL  (demo only, for testing)

The signal format (agreed with Member 1):
  {symbol, action, confidence, price, atr, time, model_version, reason}
"""
from agents.indicators import atr_series


def make_signal_fn(cfg):
    source = cfg["signal_source"]

    if source == "model":
        from goldmodel import get_signal          # pip install -e ../gold_model
        return lambda candles: get_signal(candles, symbol=cfg["symbol"])

    if source in ("test_buy", "test_sell"):
        action = "BUY" if source == "test_buy" else "SELL"

        def fake_signal(candles):
            atr = atr_series(candles, 14).iloc[-1]
            return {"symbol": cfg["symbol"], "action": action, "confidence": 0.99,
                    "price": float(candles["close"].iloc[-1]), "atr": float(atr),
                    "time": str(candles["time"].iloc[-1]), "model_version": source,
                    "reason": "test signal"}
        return fake_signal

    raise ValueError(f"unknown signal_source: {source}")
