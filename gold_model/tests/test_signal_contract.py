"""Run with:  python -m pytest -q   (after training once, even on demo data)"""
import os

import pandas as pd
import pytest

from goldmodel import get_signal
from goldmodel.config import load_config

KEYS = {"symbol", "action", "confidence", "price", "atr", "time", "model_version", "reason"}
CFG = load_config()


def candles(n):
    df = pd.read_csv(os.path.join(os.path.dirname(CFG["data_csv"]), "DEMO_XAUUSD_H1.csv"))
    return df.tail(n).rename(columns={"timestamps": "time"})


def test_too_few_candles_gives_hold():
    s = get_signal(candles(50))
    assert s["action"] == "HOLD" and KEYS <= set(s)


def test_bad_input_gives_hold_not_crash():
    s = get_signal(pd.DataFrame({"x": [1, 2, 3]}))
    assert s["action"] == "HOLD" and KEYS <= set(s)


@pytest.mark.skipif(not os.path.exists(CFG["model_path"]), reason="train the model first")
def test_normal_signal_format():
    s = get_signal(candles(400))
    assert KEYS <= set(s)
    assert s["action"] in {"BUY", "SELL", "HOLD"}
    assert 0.0 <= s["confidence"] <= 1.0
