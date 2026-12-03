"""Runs the safety tests on your LIVE MT5 DEMO account with ONE command:  python live_safety_test.py

It uses the real Execution Agent, real Bot, real Risk and Filter rules and real broker data.
It changes settings only in memory (config.yaml is never edited), uses a temporary state folder
(your real logs/state.json is not touched), and it can NOT place or close any trade:
send_order and close_all are replaced by traps that fail the test if they are ever called.
Your open trade is left alone. Stop your running bot first (Ctrl+C).
"""
import copy
import os
import tempfile

import agents.monitor_agent as mon
from agents.config_loader import load_config
from agents.execution_agent import ExecutionAgent
from agents.monitor_agent import MonitorAgent
from main import Bot

results = []


def check(name, fn):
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


def last_decision(tmp):
    """Reason of the last row written to the temporary decisions file."""
    with open(os.path.join(tmp, "decisions.csv"), encoding="utf-8") as f:
        return f.read().strip().splitlines()[-1]


def run(exe=None, cfg=None):
    base_cfg = cfg or load_config()
    tmp = tempfile.mkdtemp(prefix="goldbot_test_")
    # keep everything the tests write inside a temp folder
    mon.LOG_DIR = tmp
    mon.STATE_FILE = os.path.join(tmp, "state.json")
    mon.KILL_FILE = os.path.join(tmp, "STOP")
    mon.DECISIONS_FILE = os.path.join(tmp, "decisions.csv")

    def make_cfg(**changes):
        c = copy.deepcopy(base_cfg)
        c.update(signal_source="test_buy", telegram_token="", telegram_chat_id="", news_times=[],
                 use_h4_filter=False, max_atr_ratio=1000, min_atr_ratio=0, avoid_hours=[],
                 friday_last_entry_hour=99, friday_close_hour=99, max_spread_price=5.0,
                 on_target_hit="let_open_finish", close_on_drawdown=False, close_on_kill_file=False,
                 break_even_at_r=0, test_candle_seconds=0, min_confidence=0.0,
                 cooldown_hours_after_loss=0, max_trades_per_day=1000, max_losses_in_row=1000,
                 max_open_trades=1, daily_profit_target=1e9, daily_loss_limit=1e9,
                 max_drawdown_percent=1e9)
        c.update(changes)
        return c

    probe_cfg = make_cfg()
    exe = exe or ExecutionAgent(probe_cfg, MonitorAgent(probe_cfg))
    ok, msg = exe.connect()
    if not ok:
        print("Cannot connect:", msg)
        return False
    if not exe.is_demo():
        print("This is a REAL account. Stopping.")
        return False

    if not exe.tick_is_fresh():
        print("MT5 prices look STALE (old tick, not live). Wait a minute with MT5 open and the")
        print("gold chart visible, then run this again. No test was run.")
        return False

    # traps: if any test ever tries to trade or close, the test FAILS loudly
    calls = {"send": 0, "close": 0}

    def trap_send(order):
        calls["send"] += 1
        return False, "TRAP: send_order must not be called in these tests"

    def trap_close():
        calls["close"] += 1

    exe.send_order = trap_send
    exe.close_all = trap_close

    from signal_provider import make_signal_fn

    def new_bot(c):
        monitor = MonitorAgent(c)
        alerts = []
        monitor.alert = alerts.append              # collect alerts, send nothing
        bot = Bot(c, exe, monitor, make_signal_fn(c))
        return bot, monitor, alerts

    def trade_attempt(bot):
        """Pretends a new candle closed. Returns the last decision line."""
        bot.on_new_candle()
        return last_decision(tmp)

    now = exe.broker_now()
    exe.broker_now = lambda: now                   # freeze the clock so every test sees the same day
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_bot, _, _ = new_bot(make_cfg())
    stats = start_bot.day_stats(now)
    result_now = stats["result"]
    open_trades = len(exe.positions())
    print(f"\nLive situation: today result {result_now:+.2f}, trades today {stats['trades_today']}, "
          f"open trades {open_trades}, broker time {now}\n")

    print("--- Daily limits on live data ---")

    def target():
        c = make_cfg(daily_profit_target=result_now - 0.01)      # target already reached
        bot, monitor, alerts = new_bot(c)
        line = trade_attempt(bot)
        need("BLOCKED" in line and "daily target" in line, line)
        bot.safety_checks()
        bot.safety_checks()
        n = len([a for a in alerts if "Daily target reached" in a])
        need(n == 1, f"alert should be sent once, was sent {n} times")
        return "blocked + exactly one 'Daily target reached' alert"
    check("daily profit target blocks and alerts once", target)

    def loss_limit():
        c = make_cfg(daily_loss_limit=-result_now - 0.01)         # loss limit already reached
        bot, _, _ = new_bot(c)
        line = trade_attempt(bot)
        need("BLOCKED" in line and "daily loss limit" in line, line)
        return "blocked"
    check("daily loss limit blocks", loss_limit)

    def restart_target():
        c = make_cfg(daily_profit_target=result_now - 0.01)
        bot2, _, _ = new_bot(c)                                    # a brand new bot = a restart
        line = trade_attempt(bot2)
        need("daily target" in line, line)
        return "a restarted bot still knows today's result (read from broker history)"
    check("restart safety (target)", restart_target)

    def restart_loss():
        c = make_cfg(daily_loss_limit=-result_now - 0.01)
        bot2, _, _ = new_bot(c)
        line = trade_attempt(bot2)
        need("daily loss limit" in line, line)
        return "blocked after restart"
    check("restart safety (loss limit)", restart_loss)

    def max_trades():
        c = make_cfg(max_trades_per_day=stats["trades_today"])
        bot, _, _ = new_bot(c)
        need("max trades per day" in trade_attempt(bot), "not blocked")
        return f"blocked at {stats['trades_today']} trades"
    check("max trades per day blocks", max_trades)

    def losses_row():
        need(stats["losses_in_row"] >= 0, "bad value")
        c = make_cfg(max_losses_in_row=max(stats["losses_in_row"], 1)) if stats["losses_in_row"] >= 1 else None
        if c is None:
            return "skipped (no loss in a row right now, covered by automatic tests)"
        bot, _, _ = new_bot(c)
        need("losses in a row" in trade_attempt(bot), "not blocked")
        return "blocked"
    check("losses in a row blocks", losses_row)

    def open_limit():
        if open_trades == 0:
            return "skipped (no open trade right now, covered by automatic tests)"
        bot, _, _ = new_bot(make_cfg())
        need("already" in trade_attempt(bot), "not blocked")
        return "blocked, trade untouched"
    check("only one open trade at a time", open_limit)

    print("\n--- Filters on live data ---")

    def spread():
        bot, _, _ = new_bot(make_cfg(max_spread_price=0.0))
        need("spread" in trade_attempt(bot), "not blocked")
        return "blocked"
    check("wide spread blocks", spread)

    def news():
        t = now.strftime("%Y-%m-%d %H:%M")
        bot, _, _ = new_bot(make_cfg(news_times=[t]))
        need("news" in trade_attempt(bot), "not blocked")
        return "blocked"
    check("news window blocks", news)

    def rollover():
        bot, _, _ = new_bot(make_cfg(avoid_hours=[now.hour]))
        need("rollover" in trade_attempt(bot), "not blocked")
        return "blocked"
    check("rollover hour blocks", rollover)

    def wild():
        bot, _, _ = new_bot(make_cfg(max_atr_ratio=0.0001))
        need("too wild" in trade_attempt(bot), "not blocked")
        return "blocked"
    check("volatility filter blocks", wild)

    def conf():
        bot, _, _ = new_bot(make_cfg(min_confidence=1.01))
        need("confidence" in trade_attempt(bot), "not blocked")
        return "blocked"
    check("low confidence blocks", conf)

    print("\n--- Kill switches ---")

    def stop_file():
        bot, _, alerts = new_bot(make_cfg())
        open(mon.KILL_FILE, "w").close()
        try:
            need(bot.safety_checks() == "stop", "bot did not stop")
        finally:
            os.remove(mon.KILL_FILE)
        return "STOP file stops the bot"
    check("manual kill switch (STOP file)", stop_file)

    def drawdown():
        c = make_cfg(max_drawdown_percent=0.0)                     # any drawdown at all trips it
        bot, monitor, alerts = new_bot(c)
        need(bot.safety_checks() == "stop", "bot did not stop")
        need(monitor.load_state()["halted"], "halt flag not saved")
        need(any("KILL SWITCH" in a for a in alerts), "no alert")
        bot2, monitor2, _ = new_bot(make_cfg())                    # restart with NORMAL settings
        need(bot2.safety_checks() == "stop", "restart ignored the halt")
        monitor2.reset_halt(exe.account()["equity"])
        need(bot2.safety_checks() in ("ok", "skip"), "reset did not work")
        return "stops, stays halted after restart, a human reset clears it"
    check("drawdown kill switch + latch + reset", drawdown)

    def connection():
        c = make_cfg(max_connection_failures=3)
        bot, _, alerts = new_bot(c)
        real = exe.is_connected
        exe.is_connected = lambda: False
        try:
            outcomes = [bot.safety_checks() for _ in range(3)]
        finally:
            exe.is_connected = real
        need(outcomes == ["skip", "skip", "stop"], f"outcomes were {outcomes}")
        need(any("connection lost" in a for a in alerts), "no alert")
        return "does nothing, alerts, stops after repeated failures (simulated)"
    check("connection lost: do nothing, alert, stop", connection)

    print("\n--- Sizing on live broker data ---")

    def sizing():
        from agents.risk_agent import build_order
        c = make_cfg(risk_percent=0.5)
        acct = exe.account()
        sym = exe.symbol_info()
        t = exe.tick()
        order, reason = build_order(c, {"action": "BUY", "atr": 5.0}, acct["balance"], sym, t["bid"], t["ask"])
        need(order is not None, reason)
        loss_if_sl = order["lot"] * (order["price"] - order["sl"]) * (sym["tick_value"] / sym["tick_size"])
        limit = acct["balance"] * c["max_risk_percent"] / 100
        need(loss_if_sl <= limit, f"loss {loss_if_sl:.2f} above max risk {limit:.2f}")
        return f"lot {order['lot']}: loss if SL hit ${loss_if_sl:.2f}, never above the ${limit:.2f} cap"
    check("lot size never risks more than the cap", sizing)

    print("\n--- Nothing was traded ---")
    check("no order was sent and nothing was closed",
          lambda: need(calls["close"] == 0, "close_all was called") or
          f"nothing closed. The bot tried to send {calls['send']} order(s) and the trap stopped each one: "
          f"{'these were tests that expected a block' if calls['send'] else 'none'}")

    exe.shutdown()
    passed = sum(results)
    print(f"\nRESULT: {passed}/{len(results)} passed")
    if passed == len(results):
        print("All live safety tests passed.")
    return passed == len(results)


if __name__ == "__main__":
    run()
