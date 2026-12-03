"""THE BOT. Run with:  python main.py

Every loop (20 seconds) it does the SAFETY checks. Only when a NEW candle has closed does it ask
the model for a signal and run: Filter -> Risk -> Execution -> Monitor.
Rule of the system: when unsure, do nothing. Any error means HOLD and an alert, never a blind trade.
"""
import sys
import time

from agents.config_loader import load_config
from agents.execution_agent import ExecutionAgent
from agents.filter_agent import run_filters
from agents.monitor_agent import MonitorAgent, calc_day_stats
from agents.risk_agent import build_order, check_limits, drawdown_percent
from signal_provider import make_signal_fn


class Bot:
    def __init__(self, cfg, exe, monitor, signal_fn):
        self.cfg = cfg
        self.exe = exe
        self.monitor = monitor
        self.signal_fn = signal_fn
        self.last_candle_time = None      # the newest candle we already handled
        self.failures = 0                 # connection failures in a row
        self.target_alert_day = None      # so the "target reached" message is sent once a day
        self.stale_reported = False       # so the "stale prices" message is not repeated every loop
        self.last_fast_run = 0.0          # only used by the demo test mode (test_candle_seconds)

    # ------------------------------------------------------------------ safety, every loop
    def day_stats(self, now):
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)   # broker midnight
        deals = self.exe.deals_today(day_start)
        open_profit = sum(p["profit"] for p in self.exe.positions())
        return calc_day_stats(deals, open_profit, day_start)

    def safety_checks(self):
        """Returns "stop" (shut the bot down), "skip" (do nothing this loop) or "ok"."""
        # 1. manual kill switch: create a file called STOP
        if self.monitor.kill_file_exists():
            self.monitor.alert("STOP file found. Bot is shutting down.")
            if self.cfg["close_on_kill_file"]:
                self.exe.close_all()
            return "stop"

        # 2. connection. If broken: do nothing, alert, try again, give up after a few failures
        if not self.exe.is_connected():
            self.failures += 1
            self.monitor.log_error(f"connection problem ({self.failures} in a row)")
            if self.failures >= self.cfg["max_connection_failures"]:
                self.monitor.alert("MT5 connection lost. Bot stopped. Open trades keep their SL/TP.")
                return "stop"
            self.exe.connect()
            return "skip"
        self.failures = 0

        # 2b. stale prices (old tick left over after MT5 reconnects): do nothing and wait
        if self.cfg.get("check_price_freshness", True) and not self.exe.tick_is_fresh():
            if not self.stale_reported:
                self.monitor.log_error("Price data looks stale. Waiting for live prices. Doing nothing.")
                self.stale_reported = True
            return "skip"
        self.stale_reported = False

        # 3. drawdown kill switch
        account = self.exe.account()
        state = self.monitor.update_peak(account["equity"])
        if state["halted"]:
            self.monitor.alert(f"Bot is halted: {state['halt_reason']}. Reset it by hand.")
            return "stop"
        dd = drawdown_percent(account["equity"], state["peak_equity"])
        if dd >= self.cfg["max_drawdown_percent"]:
            reason = f"drawdown {dd:.1f}% from peak {state['peak_equity']:.2f}"
            self.monitor.halt(reason)
            self.monitor.alert(f"KILL SWITCH: {reason}. Trading stopped completely.")
            if self.cfg["close_on_drawdown"]:
                self.exe.close_all()
            return "stop"

        now = self.exe.broker_now()
        if now is None:
            return "skip"

        # 4. close everything before the weekend
        if now.weekday() == 4 and now.hour >= self.cfg["friday_close_hour"]:
            if self.exe.positions():
                self.monitor.alert("Friday close: closing open trades before the weekend.")
                self.exe.close_all()
            return "skip"

        # 5. daily target reached: notify once, maybe close the open trade
        stats = self.day_stats(now)
        if stats["result"] >= self.cfg["daily_profit_target"] and self.target_alert_day != now.date():
            self.target_alert_day = now.date()
            self.monitor.alert(f"Daily target reached: {stats['result']:+.2f}. "
                               f"Trading paused until tomorrow.")
            if self.cfg["on_target_hit"] == "close_all":
                self.exe.close_all()

        # 6. optional break-even
        self.manage_open_trades()
        return "ok"

    def manage_open_trades(self):
        """Break-even: once profit reaches X times the risk, move the SL to the entry price."""
        be = self.cfg["break_even_at_r"]
        if not be:
            return
        tick = self.exe.tick()
        for p in self.exe.positions():
            if not p["sl"]:
                continue
            if p["type"] == "BUY":
                risk = p["price_open"] - p["sl"]
                moved = tick["bid"] - p["price_open"]
            else:
                risk = p["sl"] - p["price_open"]
                moved = p["price_open"] - tick["ask"]
            if risk > 0 and moved >= be * risk:        # risk <= 0 means SL is already at break-even
                ok, msg = self.exe.modify_sl(p, p["price_open"])
                self.monitor.log(f"break-even ticket {p['ticket']}: {msg}")

    # ------------------------------------------------------------------ one new candle
    def on_new_candle(self):
        h1 = self.exe.get_candles("H1", self.cfg["candles_to_fetch"])
        h4 = self.exe.get_candles("H4", self.cfg["h4_candles_to_fetch"])
        if h1 is None:
            self.monitor.alert("Could not get candles. Doing nothing this candle.")
            return

        signal = self.signal_fn(h1)

        # nothing to do for HOLD
        if signal["action"] not in ("BUY", "SELL"):
            self.monitor.log_decision(signal, "HOLD", signal.get("reason", ""))
            return

        tick = self.exe.tick()
        now = self.exe.broker_now()
        if tick is None or now is None:
            self.monitor.log_decision(signal, "BLOCKED", "no price data")
            return

        # CHECK 1: Filter Agent (confidence, time, news, spread, regime, H4 trend)
        ok, reason = run_filters(self.cfg, signal, h1, h4, tick["bid"], tick["ask"], now)
        if not ok:
            self.monitor.log_decision(signal, "BLOCKED", reason)
            return

        # CHECK 2: Risk Agent limits (before the lot size is even calculated)
        account = self.exe.account()
        state = self.monitor.load_state()
        stats = self.day_stats(now)
        dd = drawdown_percent(account["equity"], state["peak_equity"])
        open_count = len(self.exe.positions())
        ok, reason = check_limits(self.cfg, stats, open_count, dd, now, state["halted"])
        if not ok:
            self.monitor.log_decision(signal, "BLOCKED", reason)
            return

        # CHECK 3: lot size, SL and TP
        symbol = self.exe.symbol_info()
        if not symbol["trade_allowed"]:
            self.monitor.log_decision(signal, "BLOCKED", "trading is closed for this symbol")
            return
        order, reason = build_order(self.cfg, signal, account["balance"], symbol,
                                    tick["bid"], tick["ask"])
        if order is None:
            self.monitor.log_decision(signal, "BLOCKED", reason)
            return

        # all checks passed: send it
        ok, message = self.exe.send_order(order)
        if ok:
            self.monitor.log_decision(signal, "TRADE", message, order)
            self.monitor.alert(f"{order['action']} {order['lot']} lot at {order['price']}, "
                               f"SL {order['sl']}, TP {order['tp']}")
        else:
            self.monitor.log_decision(signal, "BLOCKED", message, order)
            self.monitor.alert(f"Order failed: {message}")

    # ------------------------------------------------------------------ main loop
    def run(self):
        self.monitor.log("Bot started.")
        errors_in_row = 0
        while True:
            try:
                status = self.safety_checks()
                if status == "stop":
                    break
                fast = self.cfg.get("test_candle_seconds", 0)
                if status == "ok" and fast:
                    # DEMO TEST MODE: pretend a new candle closed every `fast` seconds
                    if time.time() - self.last_fast_run >= fast:
                        self.last_fast_run = time.time()
                        self.monitor.log("TEST MODE: treating this moment as a new candle")
                        self.on_new_candle()
                elif status == "ok":
                    h1 = self.exe.get_candles("H1", 3)          # only to see the newest candle time
                    if h1 is not None:
                        newest = h1["time"].iloc[-1]
                        if self.last_candle_time is None:
                            # first loop after start: remember the candle, do NOT trade on old news
                            self.last_candle_time = newest
                            self.monitor.log(f"Waiting for the next candle after {newest}")
                        elif newest != self.last_candle_time:
                            self.last_candle_time = newest
                            self.on_new_candle()
                errors_in_row = 0
            except Exception as e:        # any unexpected error: do nothing, alert, keep safe
                errors_in_row += 1
                self.monitor.log_error(f"unexpected error: {e!r}")
                if errors_in_row == 1 or errors_in_row >= 5:
                    self.monitor.alert(f"Unexpected error: {e!r}")
                if errors_in_row >= 5:
                    self.monitor.alert("Too many errors in a row. Bot stopped.")
                    break
            time.sleep(self.cfg["loop_sleep_seconds"])
        self.monitor.log("Bot stopped.")


def main():
    cfg = load_config()
    monitor = MonitorAgent(cfg)
    exe = ExecutionAgent(cfg, monitor)

    ok, message = exe.connect()
    if not ok:
        monitor.alert(f"Cannot start: {message}")
        sys.exit(1)

    account = exe.account()
    monitor.log(f"Connected: account {account['login']} on {account['server']}, "
                f"balance {account['balance']} {account['currency']}")

    # command: python main.py --reset-halt   (a human restarts the bot after the kill switch)
    if "--reset-halt" in sys.argv:
        monitor.reset_halt(account["equity"])
        print("Halt cleared. Drawdown is now measured from the current equity.")
        exe.shutdown()
        return

    # real money protection
    if not exe.is_demo() and not cfg["allow_live_account"]:
        monitor.alert("This is a REAL account and allow_live_account is false. Not starting.")
        sys.exit(1)
    if not exe.is_demo() and cfg["signal_source"] != "model":
        monitor.alert("Test signals are only allowed on a demo account. Not starting.")
        sys.exit(1)

    if not exe.is_demo() and cfg.get("test_candle_seconds", 0):
        monitor.alert("test_candle_seconds is only allowed on a demo account. Not starting.")
        sys.exit(1)

    # a leftover STOP file would stop the bot immediately, so tell the human
    if monitor.kill_file_exists():
        print("A file named STOP exists. Delete it and start again.")
        sys.exit(1)

    bot = Bot(cfg, exe, monitor, make_signal_fn(cfg))
    try:
        bot.run()
    except KeyboardInterrupt:
        monitor.log("Stopped by keyboard (Ctrl+C). Open trades keep their SL/TP.")
    finally:
        exe.shutdown()


if __name__ == "__main__":
    main()
