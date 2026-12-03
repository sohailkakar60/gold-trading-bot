"""A pretend broker with the same methods as ExecutionAgent. Lets us test the whole bot without MT5."""
from datetime import datetime

import numpy as np
import pandas as pd


def make_candles(n=500, start="2026-11-02 00:00", freq="1h", seed=1):
    rng = np.random.default_rng(seed)
    close = 2000 + np.cumsum(rng.normal(0, 3, n))
    times = pd.date_range(start, periods=n, freq=freq)
    return pd.DataFrame({"time": times, "open": close - 1, "high": close + 4, "low": close - 4,
                         "close": close, "tick_volume": 100})


class FakeExecution:
    symbol = "XAUUSD"

    def __init__(self, now=datetime(2026, 11, 25, 10, 0), balance=1000.0, connected=True):
        self.now = now
        self.balance = balance
        self.equity = balance
        self.connected = connected
        self.deals = []
        self.open = []
        self.sent_orders = []
        self.closed_all = 0
        self.bid, self.ask = 2000.00, 2000.30
        self.h1 = make_candles(500)
        self.h4 = make_candles(120, freq="4h")
        self.connect_calls = 0
        self.fresh = True

    def connect(self):
        self.connect_calls += 1
        return True, "connected"

    def tick_is_fresh(self):
        return self.fresh

    def is_connected(self):
        return self.connected

    def account(self):
        return {"balance": self.balance, "equity": self.equity, "profit": 0, "login": 1,
                "server": "fake", "currency": "USD"}

    def symbol_info(self):
        return {"point": 0.01, "digits": 2, "volume_min": 0.01, "volume_max": 100.0,
                "volume_step": 0.01, "tick_value": 1.0, "tick_size": 0.01, "contract_size": 100,
                "stops_level": 0, "trade_allowed": True}

    def tick(self):
        return {"bid": self.bid, "ask": self.ask, "time": self.now}

    def broker_now(self):
        return self.now

    def get_candles(self, timeframe="H1", count=500):
        return (self.h1 if timeframe == "H1" else self.h4).tail(count)

    def positions(self):
        return self.open

    def deals_today(self, day_start):
        return [d for d in self.deals if d["time"] >= day_start]

    def send_order(self, order):
        self.sent_orders.append(order)
        self.open.append({"ticket": len(self.sent_orders), "type": order["action"],
                          "volume": order["lot"], "price_open": order["price"],
                          "sl": order["sl"], "tp": order["tp"], "profit": 0.0})
        return True, "opened (fake)"

    def modify_sl(self, position, new_sl):
        position["sl"] = new_sl
        return True, "moved"

    def close_all(self):
        self.closed_all += 1
        self.open = []
