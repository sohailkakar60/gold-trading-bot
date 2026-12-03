"""Tests EVERY agent against your live MT5 DEMO account and prints PASS / FAIL for each.
Does not trade.   Run:  python check_all.py
(Orders are tested separately by:  python test_order.py)
"""
from agents.config_loader import load_config
from agents.execution_agent import ExecutionAgent
from agents.filter_agent import run_filters
from agents.monitor_agent import MonitorAgent, calc_day_stats
from agents.risk_agent import build_order, check_limits, drawdown_percent
from signal_provider import make_signal_fn

results = []


def check(name, fn):
    """Runs one test. Any error = FAIL with the reason."""
    try:
        info = fn()
        print(f"  PASS  {name}  {info or ''}")
        results.append(True)
    except Exception as e:
        print(f"  FAIL  {name}  -> {e}")
        results.append(False)


def need(condition, message):
    if not condition:
        raise AssertionError(message)


def run(exe=None, cfg=None):
    cfg = cfg or load_config()
    monitor = MonitorAgent(cfg)
    exe = exe or ExecutionAgent(cfg, monitor)
    box = {}

    print("\n--- 1. EXECUTION AGENT (talks to MT5) ---")

    def connect():
        ok, msg = exe.connect()
        need(ok, msg)
        return msg
    check("connect to MT5", connect)
    if not results[-1]:
        print("\nCannot continue without a connection. Fix the message above first.")
        return False

    def account():
        a = exe.account()
        box["account"] = a
        need(a["balance"] > 0, "balance is zero")
        return f"login {a['login']}, balance {a['balance']} {a['currency']}"
    check("read account", account)

    def demo():
        need(exe.is_demo(), "this is a REAL account")
        return "demo account"
    check("account is DEMO", demo)

    def symbol():
        s = exe.symbol_info()
        box["symbol"] = s
        need(s["trade_allowed"], "trading is closed for this symbol right now (weekend?)")
        need(s["tick_size"] > 0 and s["tick_value"] > 0, "tick size/value missing")
        return (f"contract {s['contract_size']}, min lot {s['volume_min']}, "
                f"step {s['volume_step']}, tick_value {s['tick_value']}")
    check("symbol info", symbol)

    def tick():
        t = exe.tick()
        box["tick"] = t
        need(t is not None, "no price")
        return f"bid {t['bid']} ask {t['ask']} spread {t['ask'] - t['bid']:.2f} broker time {t['time']}"
    check("live price and broker time", tick)

    def candles():
        h1 = exe.get_candles("H1", cfg["candles_to_fetch"])
        h4 = exe.get_candles("H4", cfg["h4_candles_to_fetch"])
        need(h1 is not None and len(h1) >= 250, f"H1 candles: {None if h1 is None else len(h1)} (need 250+)")
        need(h4 is not None and len(h4) > cfg["h4_sma_period"], "not enough H4 candles")
        box["h1"], box["h4"] = h1, h4
        return f"H1 {len(h1)} candles (last {h1['time'].iloc[-1]}), H4 {len(h4)} candles"
    check("closed candles H1 and H4", candles)

    def positions():
        return f"{len(exe.positions())} open trade(s) from this bot"
    check("read open positions", positions)

    def deals():
        now = exe.broker_now()
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        box["deals"] = exe.deals_today(day_start)
        box["day_start"] = day_start
        return f"{len(box['deals'])} deal(s) today"
    check("read today's deals", deals)

    print("\n--- 2. MONITOR AGENT (logs, alerts, today's result) ---")

    def day_stats():
        s = calc_day_stats(box["deals"], 0, box["day_start"])
        box["stats"] = s
        return f"today result {s['result']}, trades {s['trades_today']}, losses in row {s['losses_in_row']}"
    check("today's result", day_stats)

    def log():
        monitor.log("check_all: log test")
        return "wrote to logs/bot.log"
    check("write log", log)

    def alert():
        monitor.alert("check_all: alert test. If you see this in Telegram, alerts work.")
        has = bool(cfg.get("telegram_token") and cfg.get("telegram_chat_id"))
        return "Telegram message sent, check your phone" if has else "Telegram NOT set up (only logged)"
    check("alert", alert)

    def state():
        st = monitor.update_peak(box["account"]["equity"])
        need(st["peak_equity"] >= box["account"]["equity"], "peak not saved")
        return f"peak equity {st['peak_equity']}, halted={st['halted']}"
    check("state file (peak equity)", state)

    print("\n--- 3. RISK AGENT (limits, lot size, SL, TP) ---")

    def limits():
        state_ = monitor.load_state()
        dd = drawdown_percent(box["account"]["equity"], state_["peak_equity"])
        ok, reason = check_limits(cfg, box["stats"], len(exe.positions()), dd, box["tick"]["time"], state_["halted"])
        return f"{'ALLOWED' if ok else 'BLOCKED'}: {reason}"
    check("daily limits", limits)

    def sizing():
        fake = {"action": "BUY", "atr": 5.0}
        t = box["tick"]
        order, reason = build_order(cfg, fake, box["account"]["balance"], box["symbol"], t["bid"], t["ask"])
        need(order is not None, reason)
        need(order["sl"] < order["price"] < order["tp"], "SL/TP on the wrong side")
        return f"BUY test: lot {order['lot']}, entry {order['price']}, SL {order['sl']}, TP {order['tp']} ({order['risk_note']})"
    check("lot size, SL and TP (ATR = 5)", sizing)

    print("\n--- 4. FILTER AGENT ---")

    def filters():
        sig = {"action": "BUY", "confidence": 0.99}
        t = box["tick"]
        ok, reason = run_filters(cfg, sig, box["h1"], box["h4"], t["bid"], t["ask"], t["time"])
        return f"a BUY right now would be {'ALLOWED' if ok else 'BLOCKED'}: {reason}"
    check("all filters on live data", filters)

    print("\n--- 5. SIGNAL (teammate's model) ---")

    def model():
        sig = make_signal_fn(cfg)(box["h1"])
        for key in ("symbol", "action", "confidence", "price", "atr", "time", "model_version", "reason"):
            need(key in sig, f"signal is missing '{key}'")
        need(sig["action"] in ("BUY", "SELL", "HOLD"), "bad action")
        return f"{sig['action']} conf {sig['confidence']} reason: {sig['reason']} (model {sig['model_version']})"
    check("model signal on live candles", model)

    exe.shutdown()
    passed = sum(results)
    print(f"\nRESULT: {passed}/{len(results)} passed")
    if passed == len(results):
        print("All agents work. Next: python test_order.py")
    return passed == len(results)


if __name__ == "__main__":
    run()
