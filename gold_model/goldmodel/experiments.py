"""Tries 9 label settings (trade length, TP and SL) and ranks them with the walk-forward test.

    python -m goldmodel.experiments --csv data/XAUUSD_H1.csv

Takes about 10-20 minutes. Your fan will run. Results are also saved to reports/experiments.csv.
It does NOT change config.yaml. If one setting is clearly better, you copy its numbers there yourself.
"""
import argparse
import csv

from .config import ROOT, load_config
from .walkforward import run

GRID = [(h, tp, sl) for h in (12, 24, 48) for (tp, sl) in ((1.5, 1.5), (2.0, 1.5), (3.0, 1.5))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=None)
    ap.add_argument("--quick", action="store_true", help="faster, less tuning")
    a = ap.parse_args()
    path = a.csv or load_config()["data_csv"]

    results = []
    for i, (h, tp, sl) in enumerate(GRID, 1):
        print(f"[{i}/{len(GRID)}] horizon={h} tp_atr={tp} sl_atr={sl} ...", flush=True)
        r = run(path, quick=a.quick, overrides={"horizon_bars": h, "tp_atr": tp, "sl_atr": sl}, verbose=False)
        r.update(horizon=h, tp_atr=tp, sl_atr=sl)
        results.append(r)

    results.sort(key=lambda r: (r["lo"] if r["lo"] == r["lo"] else -9), reverse=True)
    print("\nRanked by the LOWER end of the 95% range (the pessimistic estimate):\n")
    print(f"{'horizon':>7}{'tp':>5}{'sl':>5}{'trades':>8}{'avg R':>8}{'PF':>6}{'wins':>7}{'95% range':>17}{'P(edge>0)':>11}")
    for r in results:
        rng = f"{r['lo']:+.2f} to {r['hi']:+.2f}"
        print(f"{r['horizon']:>7}{r['tp_atr']:>5}{r['sl_atr']:>5}{r['trades']:>8}{r['avg_R']:>8.2f}"
              f"{r['profit_factor']:>6.2f}{r['positive']:>4}/{r['windows']:<2}{rng:>17}{r['p_pos']:>10.0%}")

    out = ROOT / "reports" / "experiments.csv"
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        w.writeheader()
        w.writerows(results)
    print(f"\nSaved -> {out}")
    good = [r for r in results if r["ok"]]
    print(f"\nYou tried {len(GRID)} settings, so the best one looks better than it really is (luck).")
    if good:
        b = good[0]
        print(f"Passed the strict test: horizon={b['horizon']}, tp_atr={b['tp_atr']}, sl_atr={b['sl_atr']}. "
              "Do NOT trust it yet: confirm on 3-5 years of broker data.")
    else:
        print("None passed the strict test (100+ trades, 95% range above zero, most windows positive).")
        print("That is a valid result: with this data and these features, no setting shows a reliable edge.")


if __name__ == "__main__":
    main()
