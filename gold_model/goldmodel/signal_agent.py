"""The model's public face. The agents project calls ONE function:

    from goldmodel import get_signal
    signal = get_signal(candles_df)

Input : pandas DataFrame of CLOSED candles (oldest first) with columns
        time, open, high, low, close, tick_volume (or volume). At least `min_candles` rows.
Output: dict {symbol, action, confidence, price, atr, time, model_version, reason}
        action is "BUY", "SELL" or "HOLD". On any problem it returns HOLD with a reason.
"""
import json
import os

import joblib
import numpy as np
import pandas as pd

from .config import load_config
from .features import add_features, normalize_candles

_CACHE = {}


def _load(cfg):
    key = (cfg["model_path"], os.path.getmtime(cfg["model_path"]))
    if _CACHE.get("key") != key:  # reloads automatically after retraining
        with open(cfg["meta_path"], encoding="utf-8") as f:
            _CACHE.update(key=key, model=joblib.load(cfg["model_path"]), meta=json.load(f))
    return _CACHE["model"], _CACHE["meta"]


def _hold(symbol, reason, price=None, atr=None, when=None, version=None):
    return {"symbol": symbol, "action": "HOLD", "confidence": 0.0, "price": price, "atr": atr,
            "time": when, "model_version": version, "reason": reason}


def get_signal(candles, symbol=None, cfg=None):
    cfg = cfg or load_config()
    symbol = symbol or cfg["symbol"]
    try:
        d = normalize_candles(candles)
    except Exception as e:
        return _hold(symbol, f"bad candle data: {e}")
    when = str(d.index[-1]) if len(d) else None
    price = float(d["close"].iloc[-1]) if len(d) else None

    if len(d) < cfg["min_candles"]:
        return _hold(symbol, f"need {cfg['min_candles']} candles, got {len(d)}", price, None, when)
    try:
        model, meta = _load(cfg)
    except Exception as e:
        return _hold(symbol, f"model not available: {e}", price, None, when)

    need = meta.get("min_candles", cfg["min_candles"])
    if len(d) < need:
        return _hold(symbol, f"need {need} candles for this model, got {len(d)}", price, None, when, meta["version"])
    if "macro" in meta.get("feature_set", "v1"):
        return _hold(symbol, "macro feature set is research only (not supported live)", price, None, when, meta["version"])

    f = add_features(d, meta["atr_period"]).iloc[-1]
    x = f[meta["features"]].to_numpy(dtype=float)
    atr_now = float(f["atr"]) if not np.isnan(f["atr"]) else None
    if np.isnan(x).any():
        return _hold(symbol, "features not ready", price, atr_now, when, meta["version"])

    proba = model.predict_proba(pd.DataFrame([x], columns=meta["features"]))[0]
    best = int(proba.argmax())
    conf = float(proba[best])
    action = meta["classes"][str(best)]
    if action != "HOLD" and conf < meta["confidence_threshold"]:
        return {"symbol": symbol, "action": "HOLD", "confidence": round(conf, 4), "price": price,
                "atr": atr_now, "time": when, "model_version": meta["version"],
                "reason": f"confidence below threshold {meta['confidence_threshold']}"}
    return {"symbol": symbol, "action": action, "confidence": round(conf, 4), "price": price,
            "atr": atr_now, "time": when, "model_version": meta["version"], "reason": "ok"}
