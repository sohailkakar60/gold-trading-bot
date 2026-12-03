# Gold Signal Model (XGBoost) - Final Version

> **Status: research prototype. Not proven profitable. Not for real money.** See [RESULTS.md](RESULTS.md) for the honest test results.

Turns XAUUSD hourly candles into a BUY / SELL / HOLD signal: the "Brain" of an AI gold trading bot.
The agents project (the "Body": risk, execution, monitoring) only ever calls ONE function: `get_signal(candles)`.

## Quick start (Windows, one time)
```
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e .
python -m pytest -q
```
Mac: use `source .venv/bin/activate`. If XGBoost cannot load (Intel Mac), set `algorithm: hist_gb` in config.yaml.

## Workflow
```
# 1. Data: export XAUUSD H1 from MT5 (Windows, MT5 open and logged in) ...
python -m goldmodel.export_mt5_data --symbol XAUUSD --tf H1 --bars 45000
#    ... or, without MT5 (about 2 years): python -m goldmodel.download_yahoo
#    ... or convert a file exported from MT5 on a Mac: python -m goldmodel.convert_mt5_export "file.csv"

# 2. Phase 2: one fair, pre-registered comparison of 3 feature sets. Run it ONCE.
python -m goldmodel.download_macro            # optional: dollar index and yields
python -m goldmodel.phase2 --csv data/XAUUSD_H1.csv

# 3. Train the final model (set feature_set in config.yaml first) and test it
python -m goldmodel.train --csv data/XAUUSD_H1.csv
python -m goldmodel.walkforward --csv data/XAUUSD_H1.csv

# 4. See what the model says right now (no trading)
python show_signal.py
```
A version passes Phase 2 only with 300+ trades, a widened 95% range above zero, profit factor 1.15+, and 70%+ positive windows.

## Files
| File | Job |
|---|---|
| `config.yaml` | All numbers: algorithm, feature set, TP/SL multiples, split, spread, threshold |
| `goldmodel/features.py` | Indicators plus 4-hour and daily trend, ADX, optional macro inputs (no future data used) |
| `goldmodel/labels.py` | Did a BUY or SELL hit take profit before stop loss? |
| `goldmodel/modeling.py` | Builds and fits the model (XGBoost or scikit-learn), shared by training and testing |
| `goldmodel/train.py` | Time split, training, threshold tuning, final test, saves the model |
| `goldmodel/backtest.py` | Honest backtest in R with spread, baseline rules, confidence ranges |
| `goldmodel/walkforward.py` | Tests across several time windows with a verdict |
| `goldmodel/phase2.py` | The pre-registered comparison of feature sets |
| `goldmodel/experiments.py` | Tries trade length and TP/SL settings (use sparingly) |
| `goldmodel/signal_agent.py` | `get_signal()`: the only thing the agents call |
| `tests/` | Output format test and a test proving no feature uses the future |
| `integration_example.py` | The hourly loop for the agents project (Windows + MT5) |

## The contract with the agents project
Input: DataFrame of CLOSED candles, oldest first, columns `time, open, high, low, close, tick_volume`. Pass at least 1500 candles (the model replies HOLD with a reason if it gets fewer).

Output: `{"symbol", "action": "BUY"|"SELL"|"HOLD", "confidence", "price", "atr", "time", "model_version", "reason"}`

The Risk Agent must use the same numbers as training: stop loss = `sl_atr` x `atr`, take profit = `tp_atr` x `atr` (see config.yaml). Any problem returns HOLD, never a crash.

## Sharing and retraining
Data and trained model files are not stored in the repository (see .gitignore). Retrain with the commands above, or share the `models/` folder privately. The machine loading a model needs the same libraries (`pip install -r requirements.txt`).

Trading involves substantial risk of loss. This is educational and not financial advice.
