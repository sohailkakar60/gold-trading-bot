"""Tests deals_today with a pretend MT5, including a trade closed BY HAND (magic 0)."""
from datetime import datetime
from types import SimpleNamespace as NS

import agents.execution_agent as ea
from agents.execution_agent import ExecutionAgent
from tests.helpers import fixed_cfg


def epoch(dt):
    return int((dt - datetime(1970, 1, 1)).total_seconds())


class FakeMT5:
    DEAL_ENTRY_IN, DEAL_ENTRY_OUT, DEAL_ENTRY_INOUT, DEAL_ENTRY_OUT_BY = 0, 1, 2, 3

    def __init__(self, deals):
        self.deals = deals

    def history_deals_get(self, a, b):
        return self.deals


def deal(hour, entry, profit, position, magic, symbol="XAUUSD", day=1):
    return NS(time=epoch(datetime(2026, 12, day, hour)), entry=entry, profit=profit, commission=0.0,
              swap=0.0, fee=0.0, magic=magic, symbol=symbol, position_id=position)


def make_agent(monkeypatch, deals):
    cfg = fixed_cfg()
    agent = ExecutionAgent(cfg, monitor=None)
    monkeypatch.setattr(ea, "mt5", FakeMT5(deals))
    monkeypatch.setattr(agent, "broker_now", lambda: datetime(2026, 12, 1, 15))
    return agent, cfg["magic_number"]


def test_manual_close_is_counted(monkeypatch):
    agent, magic = make_agent(monkeypatch, [])
    agent_deals = [
        deal(9, 0, 0.0, 111, magic),           # bot opens trade 111
        deal(10, 1, 1.48, 111, 0),             # you close it BY HAND: magic 0
        deal(11, 0, 0.0, 222, magic),          # bot opens trade 222
        deal(12, 1, -6.0, 222, magic),         # closed by SL: keeps magic
    ]
    ea.mt5.deals = agent_deals
    result = agent.deals_today(datetime(2026, 12, 1))
    assert sum(d["profit"] for d in result if d["entry"] == "out") == 1.48 - 6.0
    assert len([d for d in result if d["entry"] == "in"]) == 2


def test_other_trades_and_symbols_ignored(monkeypatch):
    agent, magic = make_agent(monkeypatch, [])
    ea.mt5.deals = [
        deal(9, 0, 0.0, 333, 0),                         # a trade YOU opened by hand: not ours
        deal(10, 1, 50.0, 333, 0),
        deal(9, 0, 0.0, 444, magic, symbol="EURUSD"),    # another symbol
        deal(10, 1, 9.0, 444, magic, symbol="EURUSD"),
        deal(0, 2, 0.0, 0, 0),                           # balance deposit
    ]
    assert agent.deals_today(datetime(2026, 12, 1)) == []


def test_yesterday_not_returned(monkeypatch):
    agent, magic = make_agent(monkeypatch, [])
    ea.mt5.deals = [deal(9, 0, 0.0, 555, magic, day=1), deal(10, 1, 5.0, 555, magic, day=1)]
    assert agent.deals_today(datetime(2026, 12, 2)) == []


def test_tick_freshness(monkeypatch):
    from datetime import datetime, timedelta, timezone
    agent, _ = make_agent(monkeypatch, [])
    utc = datetime.now(timezone.utc).replace(tzinfo=None)

    def with_tick(t):
        monkeypatch.setattr(agent, "tick", lambda: {"bid": 1, "ask": 1, "time": t})
        return agent.tick_is_fresh()

    assert with_tick(utc + timedelta(hours=2, seconds=-30))        # broker UTC+2, live tick
    assert with_tick(utc + timedelta(hours=3, minutes=2))          # broker UTC+3, 2 min old
    assert not with_tick(utc + timedelta(hours=2) - timedelta(hours=17, minutes=20))   # your stale tick
    monkeypatch.setattr(agent, "tick", lambda: None)
    assert not agent.tick_is_fresh()
