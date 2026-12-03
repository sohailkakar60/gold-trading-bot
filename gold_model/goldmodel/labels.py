"""Creates the answer (label) for every candle: BUY, SELL or HOLD.

For each candle we pretend to enter on the NEXT candle's open and look forward:
  BUY  (1): a long trade reaches TP before SL, and a short does not
  SELL (2): a short trade reaches TP before SL, and a long does not
  HOLD (0): everything else
If TP and SL are touched inside the same candle we assume SL came first (conservative).
"""
import numpy as np
import pandas as pd


def make_labels(df, tp_atr=2.0, sl_atr=1.5, horizon=24):
    o, h, l = df["open"].to_numpy(), df["high"].to_numpy(), df["low"].to_numpy()
    a = df["atr"].to_numpy()
    n = len(df)
    y = np.full(n, np.nan)
    for i in range(n - horizon - 1):
        if np.isnan(a[i]) or a[i] <= 0:
            continue
        entry = o[i + 1]
        l_tp, l_sl = entry + tp_atr * a[i], entry - sl_atr * a[i]
        s_tp, s_sl = entry - tp_atr * a[i], entry + sl_atr * a[i]
        long_res = short_res = 0
        for j in range(i + 1, i + 1 + horizon):
            if long_res == 0:
                if l[j] <= l_sl:
                    long_res = -1
                elif h[j] >= l_tp:
                    long_res = 1
            if short_res == 0:
                if h[j] >= s_sl:
                    short_res = -1
                elif l[j] <= s_tp:
                    short_res = 1
            if long_res != 0 and short_res != 0:
                break
        if long_res == 1 and short_res != 1:
            y[i] = 1
        elif short_res == 1 and long_res != 1:
            y[i] = 2
        else:
            y[i] = 0
    return pd.Series(y, index=df.index, name="label")
