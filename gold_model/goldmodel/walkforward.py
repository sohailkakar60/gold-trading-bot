"""Walk-forward test: train on one period, test on the NEXT, slide forward, repeat.
It shows whether the model works across different market periods or only in one lucky window.

    python -m goldmodel.walkforward --csv data/XAUUSD_H1.csv
"""
import argparse

import numpy as np

from .backtest import bootstrap_ci, simulate, stats
from .config import load_config
from .features import add_features, feature_list, load_candles, load_macro
from .labels import make_labels
from .modeling import fit_model, resolve_algo
from .train import to_signals


def run(csv, quick=False, overrides=None, verbose=True, alpha=0.05, min_trades=100, min_pf=0.0, min_pos=0.6):
    cfg = load_config()
    cfg.update(overrides or {})
    h = cfg["horizon_bars"]
    fset = cfg.get("feature_set", "v1")
    algo = resolve_algo(cfg)
    FEATURES = feature_list(fset)
    macro = load_macro(cfg["macro_csv"]) if "macro" in fset else None
    df = add_features(load_candles(csv), cfg["atr_period"], macro)
    df["label"] = make_labels(df, cfg["tp_atr"], cfg["sl_atr"], h)
    data = df.dropna(subset=FEATURES + ["label", "atr"]).copy()
    data["label"] = data["label"].astype(int)
    n = len(data)
    train_n, val_n, test_n = int(n * 0.45), int(n * 0.08), int(n * 0.08)
    if verbose:
        print(f"Algorithm: {algo} | feature set: {fset}")
        print(f"{n} usable candles. Each window: train {train_n}, validate {val_n}, test {test_n}\n")
        print(f"{'window':<8}{'test period':<26}{'trades':>7}{'win%':>7}{'avg R':>8}{'profit f.':>10}")

    all_r, rows, start, k = [], [], 0, 1
    while start + train_n + val_n + test_n + 2 * h <= n:
        a = start
        tr = data.iloc[a: a + train_n]
        va = data.iloc[a + train_n + h: a + train_n + h + val_n]
        te = data.iloc[a + train_n + val_n + 2 * h: a + train_n + val_n + 2 * h + test_n]
        start += test_n
        if set(tr["label"].unique()) != {0, 1, 2}:
            continue
        model, _ = fit_model(tr, va, FEATURES, algo, quick)
        p_va = model.predict_proba(va[FEATURES])
        thr, best_exp = 0.45, -1e9
        for t in np.arange(0.35, 0.70, 0.05):
            r, _ = simulate(va, to_signals(p_va, t), cfg["tp_atr"], cfg["sl_atr"], h, cfg["spread_price"])
            if len(r) >= 15 and r.mean() > best_exp:
                thr, best_exp = float(t), float(r.mean())
        r_te, _ = simulate(te, to_signals(model.predict_proba(te[FEATURES]), thr),
                           cfg["tp_atr"], cfg["sl_atr"], h, cfg["spread_price"])
        s = stats(r_te)
        rows.append(s)
        all_r.append(r_te)
        period = f"{str(te.index[0])[:10]} to {str(te.index[-1])[:10]}"
        if verbose:
            print(f"{k:<8}{period:<26}{s['trades']:>7}{s['win_rate'] * 100:>6.0f}%{s['expectancy_R']:>8.2f}{s['profit_factor']:>10.2f}")
        k += 1

    if not rows:
        raise SystemExit("Not enough data for even one window. Use more candles.")
    r_all = np.concatenate(all_r)
    s = stats(r_all)
    lo, hi, ppos = bootstrap_ci(r_all, alpha=alpha)
    positive = sum(1 for x in rows if x["expectancy_R"] > 0)
    ok = (s["trades"] >= min_trades and lo == lo and lo > 0 and positive >= min_pos * len(rows)
          and s["profit_factor"] >= min_pf)
    if verbose:
        print(f"\nALL WINDOWS TOGETHER: {s['trades']} trades | average {s['expectancy_R']:+.2f}R per trade | "
              f"profit factor {s['profit_factor']} | worst drawdown {s['max_drawdown_R']}R")
        print(f"Windows with a positive average: {positive} of {len(rows)}")
        if lo == lo:
            print(f"95% range for the average result: {lo:+.2f}R to {hi:+.2f}R | chance the true edge is above zero: {ppos:.0%}")
        if ok:
            print("VERDICT: consistent across windows. Promising, but confirm on demo trading.")
        else:
            print("VERDICT: not convincing. The result could be luck. Do not trade it with real money.")
    return {"trades": s["trades"], "avg_R": s["expectancy_R"], "profit_factor": s["profit_factor"],
            "max_dd_R": s["max_drawdown_R"], "positive": positive, "windows": len(rows),
            "win_rate": float((r_all > 0).mean()), "lo": lo, "hi": hi, "p_pos": ppos, "ok": ok}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=None)
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    run(a.csv or load_config()["data_csv"], a.quick)
