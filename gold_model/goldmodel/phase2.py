"""PHASE 2: one fair, pre-registered comparison. Run it ONCE.

    python -m goldmodel.phase2 --csv data/XAUUSD_H1.csv

It tests up to 3 feature sets (v1 original, v2 adds 4-hour/daily trend, v2_macro adds dollar and yields)
with the walk-forward test. Because up to 3 versions are tried, the confidence range is widened
(Bonferroni) so that picking the best of 3 does not fool us.

PASS only if ALL are true for a version:
  1. at least 300 trades in total
  2. the widened 95% range for the average result per trade is entirely above zero
  3. profit factor at least 1.15
  4. at least 70% of the windows are positive
"""
import argparse
import csv
import math
import os

from .config import ROOT, load_config
from .walkforward import run


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=None)
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    cfg = load_config()
    path = a.csv or cfg["data_csv"]

    sets = ["v1", "v2"] + (["v2_macro"] if os.path.exists(cfg.get("macro_csv", "")) else [])
    alpha = 0.05 / len(sets)
    print(f"Testing {len(sets)} feature sets: {sets}. Widened range level: {100 * (1 - alpha):.1f}%\n")
    res = []
    for fs in sets:
        print(f"Running {fs} ...", flush=True)
        r = run(path, quick=a.quick, overrides={"feature_set": fs}, verbose=False, alpha=alpha,
                min_trades=300, min_pf=1.15, min_pos=0.7)
        r["feature_set"] = fs
        res.append(r)

    print(f"\n{'set':<10}{'trades':>7}{'win%':>6}{'avg R':>8}{'PF':>6}{'pos.win':>9}{'widened range':>18}{'PASS':>6}")
    for r in res:
        rng = f"{r['lo']:+.2f} to {r['hi']:+.2f}"
        print(f"{r['feature_set']:<10}{r['trades']:>7}{r['win_rate'] * 100:>5.0f}%{r['avg_R']:>8.2f}"
              f"{r['profit_factor']:>6.2f}{r['positive']:>6}/{r['windows']:<2}{rng:>18}{'YES' if r['ok'] else 'no':>6}")

    out = ROOT / "reports" / "phase2.csv"
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(res[0].keys()))
        w.writeheader()
        w.writerows(res)
    print(f"\nSaved -> {out}")
    winners = [r for r in res if r["ok"]]
    if winners:
        b = max(winners, key=lambda r: r["lo"])
        print(f"RESULT: '{b['feature_set']}' passed the pre-registered test. Next: set feature_set: {b['feature_set']} "
              "in config.yaml, retrain, and run a long DEMO account test before any real money.")
    else:
        print("RESULT: no version passed. With these inputs, no reliable edge was found. Report this honestly.")


if __name__ == "__main__":
    main()
