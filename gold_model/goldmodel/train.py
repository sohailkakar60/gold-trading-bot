"""Train the model. Run from the project root:

    python -m goldmodel.train --csv data/XAUUSD_H1.csv
"""
import argparse
import json
import os
from datetime import datetime

import joblib
import numpy as np
from sklearn.inspection import permutation_importance
from sklearn.metrics import classification_report

from .backtest import baseline_signals, bootstrap_ci, simulate, stats
from .config import ROOT, load_config
from .features import add_features, feature_list, load_candles, load_macro
from .labels import make_labels
from .modeling import fit_model, resolve_algo


def to_signals(proba, threshold):
    best = proba.argmax(axis=1)
    conf = proba.max(axis=1)
    return np.where((best != 0) & (conf >= threshold), best, 0)


def train(csv_path=None, cfg=None, quick=False):
    cfg = cfg or load_config()
    csv_path = csv_path or cfg["data_csv"]
    h = cfg["horizon_bars"]
    fset = cfg.get("feature_set", "v1")
    FEATURES = feature_list(fset)
    algo = resolve_algo(cfg)
    macro = None
    if "macro" in fset:
        if not os.path.exists(cfg["macro_csv"]):
            raise SystemExit("feature_set v2_macro needs data/macro_daily.csv. Run: python -m goldmodel.download_macro")
        macro = load_macro(cfg["macro_csv"])

    print(f"Loading candles: {csv_path}   (feature set: {fset}, {len(FEATURES)} features)")
    df = add_features(load_candles(csv_path), cfg["atr_period"], macro)
    df["label"] = make_labels(df, cfg["tp_atr"], cfg["sl_atr"], h)
    data = df.dropna(subset=FEATURES + ["label", "atr"]).copy()
    data["label"] = data["label"].astype(int)
    print(f"Usable candles: {len(data)}  ({data.index[0]} to {data.index[-1]})")
    if len(data) < 2000:
        print("WARNING: very little data. Use 3-5 years of H1 candles for a real result.")

    # Time-based split with a gap of `h` candles so no label peeks into the next part
    n = len(data)
    i1, i2 = int(n * cfg["train_frac"]), int(n * (cfg["train_frac"] + cfg["val_frac"]))
    tr, va, te = data.iloc[: i1 - h], data.iloc[i1: i2 - h], data.iloc[i2:]
    print(f"Train {len(tr)} | Validation {len(va)} | Test {len(te)}")
    if set(tr["label"].unique()) != {0, 1, 2}:
        raise SystemExit("Training data is missing a class (BUY, SELL or HOLD). Use more data.")

    print(f"Algorithm: {algo}")
    model, note = fit_model(tr, va, FEATURES, algo, quick)
    print(f"Chosen model size: {note}")

    # Tune the confidence threshold on VALIDATION data only
    p_va = model.predict_proba(va[FEATURES])
    best_thr, best_exp = cfg["confidence_threshold"], -1e9
    for thr in np.arange(0.35, 0.80, 0.05):
        r, _ = simulate(va, to_signals(p_va, thr), cfg["tp_atr"], cfg["sl_atr"], h, cfg["spread_price"])
        if len(r) >= 20 and r.mean() > best_exp:
            best_thr, best_exp = float(round(thr, 2)), float(r.mean())
    print(f"Chosen confidence threshold: {best_thr}")

    # Final test: touched once, at the end
    p_te = model.predict_proba(te[FEATURES])
    r_model, _ = simulate(te, to_signals(p_te, best_thr), cfg["tp_atr"], cfg["sl_atr"], h, cfg["spread_price"])
    r_base, _ = simulate(te, baseline_signals(te), cfg["tp_atr"], cfg["sl_atr"], h, cfg["spread_price"])
    s_model, s_base = stats(r_model), stats(r_base)

    print("\n=== TEST RESULTS (data the model never saw, spread included) ===")
    print(f"{'metric':<16}{'Model':>12}{'Baseline':>12}")
    for k in s_model:
        print(f"{k:<16}{s_model[k]:>12}{s_base[k]:>12}")
    lo, hi, ppos = bootstrap_ci(r_model)
    if lo == lo:
        print(f"\nAverage result per trade, 95% range: {lo:+.2f}R to {hi:+.2f}R | chance the true edge is above zero: {ppos:.0%}")
        if lo <= 0:
            print("The range includes zero or below, so this result could be luck.")
    print("\nClassification report on test candles:")
    print(classification_report(te["label"], p_te.argmax(axis=1), target_names=["HOLD", "BUY", "SELL"], zero_division=0))
    if s_model["trades"] < 100 or s_model["profit_factor"] < 1.3 or s_model["expectancy_R"] <= s_base["expectancy_R"]:
        print("NOTE: not convincing yet (needs 100+ test trades, profit factor 1.3+, and better than the baseline).")
        print("      Do not trust this model. Improve features/labels, add more data, and retrain.")

    if algo == "xgboost":
        imp = model.feature_importances_.tolist()
    else:
        sub = va.tail(2000)
        pi = permutation_importance(model, sub[FEATURES], sub["label"], n_repeats=3, random_state=42)
        imp = [max(float(x), 0.0) for x in pi.importances_mean]
    importance = sorted(zip(FEATURES, imp), key=lambda x: -x[1])
    print("Top features:", ", ".join(f"{k} ({v:.3f})" for k, v in importance[:8]))

    meta = {
        "version": datetime.now().strftime("%Y%m%d-%H%M%S"), "algorithm": algo,
        "features": FEATURES, "classes": {"0": "HOLD", "1": "BUY", "2": "SELL"},
        "confidence_threshold": best_thr, "tp_atr": cfg["tp_atr"], "sl_atr": cfg["sl_atr"],
        "horizon_bars": h, "atr_period": cfg["atr_period"], "feature_set": fset,
        "min_candles": max(cfg["min_candles"], 1500 if fset != "v1" else 0),
        "trained_from": str(data.index[0]), "trained_to": str(tr.index[-1]),
        "test_from": str(te.index[0]), "test_to": str(te.index[-1]),
        "test_model": s_model, "test_baseline": s_base,
    }
    joblib.dump(model, cfg["model_path"])
    with open(cfg["meta_path"], "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    print(f"\nSaved model -> {cfg['model_path']}\nSaved meta  -> {cfg['meta_path']}")

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        plt.figure(figsize=(9, 4.5))
        plt.plot(np.cumsum(r_model), label="Model")
        plt.plot(np.cumsum(r_base), label="Baseline rules")
        plt.axhline(0, color="gray", lw=0.8)
        plt.title("Test period: cumulative result in R (after spread)")
        plt.xlabel("Trade number"); plt.ylabel("R"); plt.legend(); plt.tight_layout()
        out = ROOT / "reports" / "equity_test.png"
        plt.savefig(out, dpi=140); plt.close()
        print(f"Saved chart -> {out}")
    except Exception as e:  # chart is optional
        print("Chart skipped:", e)
    return meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=None, help="candle CSV (default: data_csv from config.yaml)")
    ap.add_argument("--quick", action="store_true", help="fast test run with fewer trees")
    args = ap.parse_args()
    train(args.csv, quick=args.quick)
