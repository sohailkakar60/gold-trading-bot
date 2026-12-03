# Results (honest summary)

**Status: research prototype. No reliable trading edge was found. Not for real money.**

## Method
- Market: gold (XAUUSD), hourly candles. All results are in R (1R = the amount risked per trade), after a 0.30 USD/oz spread cost.
- Label: a BUY/SELL trade that reaches take profit (1.5 x ATR) before stop loss (1.5 x ATR) within 24 candles.
- Model: gradient-boosted trees (XGBoost / scikit-learn). Features: RSI, MACD, ATR-scaled distances to moving averages, candle shape, time of day.
- Validation: time-ordered split (70% train, 15% validation, 15% final test) plus a 5-window walk-forward test. The walk-forward verdict needs 100+ trades, a 95% range above zero, and most windows positive.

## Test 1: Yahoo Finance gold futures, 2024-08 to 2026-11 (12,882 candles)
Nine settings (trade length 12/24/48 candles, TP/SL multiples) were tried. The best one looked promising:

| Walk-forward window | Trades | Avg R | Profit factor |
|---|---|---|---|
| 5 windows, all positive | 391 | +0.12 | 1.26 |

95% range +0.02R to +0.21R. Because 9 settings were tried, this was treated only as a lead. The final test of the saved model on the same data was negative (182 trades, -0.18R per trade, profit factor 0.69).

## Test 2 (confirmation): MT5 gold data, about 2019 to 2026 (44,775 candles)
Same settings, no further tuning.

| Window | Test period | Trades | Win rate | Avg R | Profit factor |
|---|---|---|---|---|---|
| 1 | 2023-05 to 2023-12 | 151 | 54% | +0.01 | 1.03 |
| 2 | 2023-12 to 2024-07 | 126 | 51% | -0.01 | 0.97 |
| 3 | 2024-07 to 2025-02 | 388 | 50% | -0.04 | 0.93 |
| 4 | 2025-02 to 2025-10 | 106 | 47% | -0.08 | 0.85 |
| 5 | 2025-10 to 2026-05 | 59 | 51% | 0.00 | 1.00 |
| **All** | | **830** | | **-0.03** | **0.95** |

- 1 of 5 windows positive. 95% range for the average result: -0.10R to +0.04R. Chance the true edge is above zero: 23%.
- Final holdout test (newest 15%): 55 trades, average +0.03R, profit factor 1.05, 95% range -0.25R to +0.30R. Too few trades to conclude anything.
- Verdict: **not convincing**.

## Test 3 (Phase 2): 4-hour and daily trend inputs
A pre-registered comparison of three feature sets with a widened confidence range (see `goldmodel/phase2.py`). Result: _to be added after running `python -m goldmodel.phase2`_.

## Conclusion
The promising result on 2 years of data did not hold on 7 years of data. With these features and this label, hourly gold shows no reliable edge after trading costs. The pipeline, validation tools, and safety design are complete, and they are what caught the false lead.

## Next steps (each should be tested once, with the pass criteria decided in advance)
1. Different timeframes (H4, D1), where costs weigh less.
2. Richer inputs (US dollar index, yields, session and volatility regimes).
3. Demo-account run of the full bot, to validate the execution and risk system.
4. Real money only if a future version passes the walk-forward test on unseen data.

Trading involves substantial risk of loss. This is educational and not financial advice.
