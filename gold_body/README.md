# Gold Bot - Part 2: THE BODY (safety, MT5, automation)

The Brain (teammate's `gold_model`) says BUY / SELL / HOLD. The Body decides if it is SAFE to act and places the trade.

## Files (one job each)
| File | Job |
|---|---|
| `config.yaml` | EVERY number (risk %, limits, filters). Change numbers here only |
| `agents/execution_agent.py` | Only file that talks to MT5: read account, open, move SL, close |
| `agents/risk_agent.py` | Limits, lot size, SL and TP. Can refuse any trade |
| `agents/filter_agent.py` | Spread, news, time, volatility, H4 trend, confidence |
| `agents/monitor_agent.py` | Logs, Telegram alerts, today's result, kill switch, saved peak |
| `signal_provider.py` | Connects the model (or a test signal) to the bot |
| `main.py` | The bot loop |
| `test_order.py` | Block 1: one tiny test order from code |
| `check_all.py` | Tests every agent live on MT5, no trading |
| `status.py` | Prints balance, today's result, open trades |
| `tests/` | 47 automatic tests (no MT5 needed) |

## Setup (Windows, MT5 installed and logged in to a DEMO account)
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -e ..\gold_model          (teammate's model, folder next to this one)
```
In MT5: Tools > Options > Expert Advisors > tick "Allow algorithmic trading", and make the **Algo Trading** button green.
Open `config.yaml` and check `symbol` matches the exact name in MT5 Market Watch (some brokers use `XAUUSDm` or `GOLD`).

## Run order
1. `python -m pytest -q`        all tests must pass
2. `python test_order.py`       opens and closes one tiny demo trade. Check MT5 History
3. `python main.py`             starts the bot (demo)
4. `python status.py`           look at the status any time (second terminal)

## Safety you control
- **Stop the bot:** create an empty file named `STOP` in this folder. Delete it before starting again.
- **Drawdown kill switch:** at 8% below peak equity the bot closes trades, alerts, and stays stopped even after a restart. Restart only by hand: `python main.py --reset-halt`
- **Real account is blocked** until `allow_live_account: true`. Keep it false until the Section 16 checklist is done.
- **Telegram alerts:** copy `secrets.yaml.example` to `secrets.yaml`, fill token and chat id. Never push secrets.yaml.
- **News:** add times (broker time) to `news_times` in config.yaml, e.g. US CPI, NFP, FOMC.

## Chaos tests (Block 3, on DEMO)
Set `signal_source: test_buy` (demo only) so the bot trades every candle, then:
| Test | Expected |
|---|---|
| Close MT5 while running | Bot tries to reconnect, alerts, stops after 5 failures. No trade |
| Turn off internet | Same |
| Set `daily_profit_target: 1`, `signal_source: test_buy` | After the first winner: alert "Daily target reached", no new trades |
| Set `daily_loss_limit: 1` | After a loss: blocked, "daily loss limit" in decisions.csv |
| Set `max_spread_price: 0.01` | Every signal BLOCKED "spread" |
| Create `STOP` file | Bot stops within 20 seconds |
| Set `max_drawdown_percent: 0.1` | Kill switch, trades closed, stays halted after restart |
Put every setting back to normal afterwards.

## Logs
- `logs/bot.log` everything that happens
- `logs/decisions.csv` one row per signal: what the model said, TRADE/HOLD/BLOCKED, and why
- `logs/state.json` peak equity and halt flag

## Connecting with the Brain (what to check together)
- Signal format must stay: `symbol, action, confidence, price, atr, time, model_version, reason`
- `sl_atr` and `tp_atr` here MUST equal the model's config.yaml (both 1.5), because the model was trained for those exact distances
- Member 1's backtester can call `check_limits`, `calc_lot`, `build_order` from `agents/risk_agent.py` (no MT5 inside)
