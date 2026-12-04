[README.md](https://github.com/user-attachments/files/35853011/README.md)
# AI Gold (XAUUSD) Trading Bot

An automatic gold trading bot for **MetaTrader 5**, built by two people:

| Part | Folder | Owner | Job |
|---|---|---|---|
| **Brain** | `gold_model/` | Ilyas | Machine learning model that predicts BUY, SELL or HOLD |
| **Body** | `gold_body/` | Muhammad Sohail | Safety rules, MT5 connection, order execution, logging |

> **Status: demo only.** The Body is complete and fully tested on a demo account. The Brain did **not** show a reliable profitable edge (see Results). Do not use real money.
> This is an educational project and not financial advice.

## How it works

The two parts are never mixed. The Brain predicts. The Body decides whether it is safe to act.

```
MT5 candles -> Brain (get_signal) -> Filter Agent -> Risk Agent -> Execution Agent -> MT5
                                                                        |
                                                                  Monitor Agent (logs, alerts, kill switch)
```

Once per hourly candle, the Body asks the Brain for a signal. Any failed check ends in HOLD. When unsure, the bot does nothing.

## The Brain (`gold_model/`)

- XGBoost, supervised learning on hourly XAUUSD candles (about 44,775 real MT5 candles, 2019 to 2026)
- 22 features: RSI, MACD, ATR, moving-average distance, candle shape, hour of day
- Label: does price reach take-profit (1.5 x ATR) before stop-loss (1.5 x ATR)?
- Time-ordered split (70 / 15 / 15), 5-window walk-forward test, no-lookahead check
- One function for the Body: `get_signal(candles)` returns `symbol, action, confidence, price, atr, time, model_version, reason`

More detail: `gold_model/README.md` and `gold_model/RESULTS.md`.

## The Body (`gold_body/`)

| Agent | Job |
|---|---|
| Execution Agent | Only code that talks to MT5. Opens trades with SL and TP, closes them, verifies every order |
| Risk Agent | Lot size from a fixed risk, ATR-based SL/TP, daily limits, drawdown kill switch |
| Filter Agent | Blocks wide spread, news, rollover, extreme volatility, low confidence, and an H4 trend that disagrees |
| Monitor Agent | Logs every decision, sends alerts, rebuilds today's result from broker history |

Key safety rules (all numbers are in `gold_body/config.yaml`):

- Risk 0.5% of balance per trade (hard cap 1%), SL always set
- Daily limits: +$50 target, -$25 loss, at most 4 trades, pause after 3 losses in a row
- One open trade at a time, 2-hour cooldown after a loss
- Drawdown kill switch at 8% from peak equity (stays stopped until a human resets it)
- Create a file named `STOP` to stop the bot at any time
- Real accounts are blocked unless `allow_live_account` is changed by a human
- The bot cannot deposit or withdraw money

## Setup (Windows)

The `MetaTrader5` Python package only works on Windows with the MT5 terminal installed and logged in.

1. Install Python 3.11 or newer from python.org (tick "Add python.exe to PATH").
2. Install MetaTrader 5 and log in to a **demo** account. Turn on **Algo Trading** (green button).
3. In PowerShell:
   ```
   cd gold_body
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   python -m pip install -r ..\gold_model\requirements.txt
   python -m pip install -e ..\gold_model
   ```
4. In `gold_body/config.yaml`, set `symbol` to the exact gold name at your broker (for example `XAUUSD`, `XAUUSDm` or `GOLD`).
5. Optional alerts: copy `secrets.yaml.example` to `secrets.yaml` and add your Telegram token. This file is never uploaded.

## Run

| Command | What it does |
|---|---|
| `python verify_all.py` | Checks both parts and the connection between them (5 steps, nothing is traded) |
| `python check_all.py` | Tests every agent on live MT5 |
| `python test_order.py` | Opens and closes one tiny test trade (demo only) |
| `python main.py` | Starts the bot |
| `python status.py` | Shows balance, today's result and open trades |
| `python main.py --reset-halt` | Clears the drawdown kill switch (human only) |

Logs are written to `gold_body/logs/` (`bot.log` and `decisions.csv`).

## Testing

- 53 Body automatic tests (fake broker) and 4 Brain tests
- 10 checks that real model signals pass correctly through the Body rules
- 16 live checks of every agent on MT5, and 17 live safety-rule checks (orders blocked by traps)
- On the demo account, trades closed automatically at their stop-loss and take-profit, and the daily result matched the MT5 balance

## Results (honest)

| Test | Trades | Average | Profit factor |
|---|---|---|---|
| Walk-forward, 5 windows | 830 | -0.03 R | 0.95 |
| Final unseen test | 55 | +0.03 R | 1.05 |

The 95% range of the final test includes zero, so **no reliable edge was found**. The target was a profit factor of 1.3 or better. The model gives only about 3 to 4 signals a month.

## Next steps

1. Test H4 and daily timeframes, where costs weigh less
2. Add inputs such as the dollar index, yields and volatility regimes
3. Run a long demo and compare it with the backtest
4. Consider real money only after walk-forward tests pass and the account owner agrees in writing

## Authors

- **Muhammad Sohail**: Body (safety, MT5, automation)
- **Ilyas**: Brain (data and machine learning)
