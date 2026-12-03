"""EXECUTION AGENT: the only file that talks to MetaTrader 5.

It can: read the account, read candles, open a trade, change an SL, close a trade.
It can NOT deposit or withdraw money. That is not possible through this package.
Windows only (the MetaTrader5 package needs the MT5 terminal installed and logged in).
"""
from datetime import datetime, timedelta, timezone

import pandas as pd

try:
    import MetaTrader5 as mt5
except ImportError:          # on Mac/Linux the package does not exist. Tests use a fake instead.
    mt5 = None


class ExecutionAgent:
    def __init__(self, cfg, monitor):
        self.cfg = cfg
        self.monitor = monitor
        self.symbol = cfg["symbol"]
        self.magic = cfg["magic_number"]

    # ------------------------------------------------------------------ connection
    def connect(self):
        """Connect to the MT5 terminal. Returns (ok, message)."""
        if mt5 is None:
            return False, "MetaTrader5 package not installed (Windows only)"
        if not mt5.initialize():
            return False, f"mt5.initialize failed: {mt5.last_error()}"
        if mt5.account_info() is None:
            return False, "MT5 is not logged in to an account"
        if not mt5.terminal_info().trade_allowed:
            return False, "Algo Trading button is OFF in MT5 (turn it green)"
        if not mt5.symbol_select(self.symbol, True):
            return False, f"symbol {self.symbol} not found at this broker (check the exact name)"
        return True, "connected"

    def shutdown(self):
        if mt5 is not None:
            mt5.shutdown()

    def is_connected(self):
        """True if the terminal is running, connected to the broker, and gives data."""
        try:
            info = mt5.terminal_info()
            return (info is not None and info.connected
                    and mt5.account_info() is not None
                    and mt5.symbol_info_tick(self.symbol) is not None)
        except Exception:
            return False

    def is_demo(self):
        return mt5.account_info().trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO

    # ------------------------------------------------------------------ reading
    def account(self):
        a = mt5.account_info()
        return {"balance": a.balance, "equity": a.equity, "profit": a.profit,
                "login": a.login, "server": a.server, "currency": a.currency}

    def symbol_info(self):
        s = mt5.symbol_info(self.symbol)
        return {
            "point": s.point, "digits": s.digits,
            "volume_min": s.volume_min, "volume_max": s.volume_max, "volume_step": s.volume_step,
            "tick_value": s.trade_tick_value, "tick_size": s.trade_tick_size,
            "contract_size": s.trade_contract_size, "stops_level": s.trade_stops_level,
            "trade_allowed": s.trade_mode == mt5.SYMBOL_TRADE_MODE_FULL,
        }

    def tick(self):
        """Latest prices. 'time' is broker time (as a normal datetime)."""
        t = mt5.symbol_info_tick(self.symbol)
        if t is None:
            return None
        return {"bid": t.bid, "ask": t.ask, "time": pd.to_datetime(t.time, unit="s").to_pydatetime()}

    def tick_is_fresh(self):
        """True if the price tick is live. Broker time differs from the PC's UTC time by a whole
        number of hours (for example 2 or 3). A stale tick (old price left over after MT5
        reconnects) breaks that pattern, so the bot waits instead of trusting it."""
        t = self.tick()
        if t is None:
            return False
        pc_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        diff_hours = (t["time"] - pc_utc).total_seconds() / 3600
        minutes_off = abs(diff_hours - round(diff_hours)) * 60
        return minutes_off <= self.cfg.get("max_clock_diff_minutes", 10)

    def broker_now(self):
        t = self.tick()
        return t["time"] if t else None

    def get_candles(self, timeframe="H1", count=500):
        """CLOSED candles only, oldest first. Position 0 is the candle still forming, so we skip it."""
        frame = {"H1": mt5.TIMEFRAME_H1, "H4": mt5.TIMEFRAME_H4}[timeframe]
        rates = mt5.copy_rates_from_pos(self.symbol, frame, 1, count)
        if rates is None or len(rates) == 0:
            return None
        df = pd.DataFrame(rates)
        df["time"] = pd.to_datetime(df["time"], unit="s")
        return df

    def positions(self):
        """Our open trades only (same symbol and same magic number)."""
        found = mt5.positions_get(symbol=self.symbol)
        result = []
        for p in found or []:
            if p.magic != self.magic:
                continue
            result.append({
                "ticket": p.ticket,
                "type": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL",
                "volume": p.volume, "price_open": p.price_open,
                "sl": p.sl, "tp": p.tp, "profit": p.profit + p.swap,
            })
        return result

    def deals_today(self, day_start):
        """Our deals from the broker history since `day_start` (broker time).
        Each deal: {"time", "profit", "entry": "in"/"out"}. profit includes commission and swap.

        A trade is ours if it was OPENED with our magic number. Its closing deal is matched by
        position id, because a trade closed by hand in MT5 has magic 0 on the closing deal.
        """
        now = self.broker_now()
        # ask for a wide range, then filter by time ourselves (avoids time zone surprises)
        found = mt5.history_deals_get(now - timedelta(days=3), now + timedelta(days=2)) or []

        # step 1: which positions did this bot open?
        our_positions = set()
        for d in found:
            if d.symbol == self.symbol and d.magic == self.magic and d.entry == mt5.DEAL_ENTRY_IN:
                our_positions.add(d.position_id)

        # step 2: collect the opening and closing deals of those positions
        result = []
        for d in found:
            if d.symbol != self.symbol or d.position_id not in our_positions:
                continue
            if d.entry == mt5.DEAL_ENTRY_IN:
                entry = "in"
            elif d.entry in (mt5.DEAL_ENTRY_OUT, mt5.DEAL_ENTRY_OUT_BY, mt5.DEAL_ENTRY_INOUT):
                entry = "out"
            else:
                continue
            when = pd.to_datetime(d.time, unit="s").to_pydatetime()
            if when >= day_start:
                result.append({"time": when, "entry": entry,
                               "profit": d.profit + d.commission + d.swap + d.fee})
        return result

    # ------------------------------------------------------------------ trading
    def _filling_mode(self):
        flags = mt5.symbol_info(self.symbol).filling_mode
        if flags & 1:
            return mt5.ORDER_FILLING_FOK
        if flags & 2:
            return mt5.ORDER_FILLING_IOC
        return mt5.ORDER_FILLING_RETURN

    def send_order(self, order):
        """Opens a trade. `order` comes from risk_agent.build_order. Returns (ok, message).
        Refuses if there is no SL. After sending, it double-checks the trade exists WITH its SL."""
        if not order.get("sl"):
            return False, "refused: no stop loss"

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": self.symbol,
            "volume": order["lot"],
            "type": mt5.ORDER_TYPE_BUY if order["action"] == "BUY" else mt5.ORDER_TYPE_SELL,
            "price": order["price"],
            "sl": order["sl"],
            "tp": order["tp"],
            "deviation": self.cfg["slippage_points"],
            "magic": self.magic,
            "comment": "AIgoldbot",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": self._filling_mode(),
        }

        check = mt5.order_check(request)           # asks the broker "would this work?" first
        if check is None or check.retcode != 0:
            return False, f"order_check failed: {check.comment if check else mt5.last_error()}"

        result = mt5.order_send(request)
        if result is None:
            return False, f"order_send returned nothing: {mt5.last_error()}"
        if result.retcode != mt5.TRADE_RETCODE_DONE:
            return False, f"broker rejected order: {result.retcode} {result.comment}"

        # verify: the trade must be open and must have an SL
        mine = [p for p in self.positions() if p["ticket"] == result.order]
        if not mine:
            return False, "order accepted but position not found (check MT5 manually!)"
        if not mine[0]["sl"]:
            self.close_position(mine[0])
            return False, "position had NO stop loss, closed it immediately"
        return True, f"opened ticket {result.order} at {result.price}"

    def modify_sl(self, position, new_sl):
        """Moves the SL. It is only allowed to TIGHTEN it (never widen or remove)."""
        if position["type"] == "BUY" and new_sl < position["sl"]:
            return False, "refused: that would widen the stop loss"
        if position["type"] == "SELL" and position["sl"] and new_sl > position["sl"]:
            return False, "refused: that would widen the stop loss"
        request = {
            "action": mt5.TRADE_ACTION_SLTP,
            "symbol": self.symbol,
            "position": position["ticket"],
            "sl": new_sl,
            "tp": position["tp"],
            "magic": self.magic,
        }
        result = mt5.order_send(request)
        if result is None or result.retcode != mt5.TRADE_RETCODE_DONE:
            return False, f"modify failed: {result.comment if result else mt5.last_error()}"
        return True, "stop loss moved"

    def close_position(self, position):
        """Closes one trade by sending the opposite order. Returns True if the broker confirmed."""
        t = mt5.symbol_info_tick(self.symbol)
        if position["type"] == "BUY":
            order_type, price = mt5.ORDER_TYPE_SELL, t.bid
        else:
            order_type, price = mt5.ORDER_TYPE_BUY, t.ask
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": self.symbol,
            "volume": position["volume"],
            "type": order_type,
            "position": position["ticket"],
            "price": price,
            "deviation": self.cfg["slippage_points"],
            "magic": self.magic,
            "comment": "AIgoldbot close",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": self._filling_mode(),
        }
        result = mt5.order_send(request)
        ok = result is not None and result.retcode == mt5.TRADE_RETCODE_DONE
        if not ok:
            self.monitor.alert(f"FAILED to close ticket {position['ticket']}! Check MT5 manually.")
        return ok

    def close_all(self):
        for p in self.positions():
            self.close_position(p)
