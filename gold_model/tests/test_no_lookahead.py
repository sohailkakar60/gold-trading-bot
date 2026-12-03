"""Proves features never use future data: a feature row computed with only the past
must equal the same row computed when the future is also present."""
import numpy as np
import pandas as pd

from goldmodel.config import load_config
from goldmodel.features import add_features, feature_list, load_candles

CFG = load_config()


def test_features_do_not_use_the_future():
    import os
    path = os.path.join(os.path.dirname(CFG["data_csv"]), "DEMO_XAUUSD_H1.csv")
    full = load_candles(path).iloc[:4000]
    cols = feature_list("v2")
    f_full = add_features(full, 14)[cols]
    for t in (1700, 2500, 3300, 3999):
        f_past = add_features(full.iloc[: t + 1], 14)[cols].iloc[-1]
        a, b = f_full.iloc[t].to_numpy(float), f_past.to_numpy(float)
        both_nan = np.isnan(a) & np.isnan(b)
        assert np.allclose(a[~both_nan], b[~both_nan], rtol=1e-6, atol=1e-8), f"future leak at row {t}"
