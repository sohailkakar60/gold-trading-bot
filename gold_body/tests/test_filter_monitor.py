from datetime import datetime

import pandas as pd

from tests.helpers import fixed_cfg
from agents.filter_agent import (check_confidence, check_h4_trend, check_news, check_regime,
                                 check_spread, check_time)
from agents.monitor_agent import calc_day_stats
from tests.fake_exe import make_candles

CFG = fixed_cfg()
WED = datetime(2026, 11, 25, 10, 0)          # a Wednesday


# ---------- filters ----------
def test_low_confidence_blocked():
    assert not check_confidence(CFG, {"confidence": 0.50})[0]
    assert check_confidence(CFG, {"confidence": 0.70})[0]


def test_wide_spread_blocked():
    assert not check_spread(CFG, 2000.0, 2001.0)[0]
    assert check_spread(CFG, 2000.0, 2000.3)[0]


def test_weekend_rollover_friday():
    assert not check_time(CFG, datetime(2026, 11, 28, 10, 0))[0]     # Saturday
    assert not check_time(CFG, datetime(2026, 11, 25, 23, 30))[0]    # rollover hour
    assert not check_time(CFG, datetime(2026, 11, 27, 21, 0))[0]     # Friday evening
    assert check_time(CFG, WED)[0]


def test_news_window():
    cfg = dict(CFG, news_times=["2026-11-25 10:15"])
    assert not check_news(cfg, WED)[0]                               # 15 min before news
    assert check_news(cfg, datetime(2026, 11, 25, 14, 0))[0]
    assert check_news(CFG, WED)[0] or CFG["news_times"]              # empty list = no news


def test_h4_trend_must_agree():
    up = make_candles(120, freq="4h")
    up["close"] = range(1000, 1120)                                  # steadily rising
    down = up.copy()
    down["close"] = list(range(1120, 1000, -1))
    assert check_h4_trend(CFG, {"action": "BUY"}, up)[0]
    assert not check_h4_trend(CFG, {"action": "SELL"}, up)[0]
    assert check_h4_trend(CFG, {"action": "SELL"}, down)[0]
    assert not check_h4_trend(CFG, {"action": "BUY"}, down)[0]


def test_h4_missing_data_blocks():
    assert not check_h4_trend(CFG, {"action": "BUY"}, None)[0]


def test_wild_market_blocked():
    candles = make_candles(300)
    candles.loc[candles.index[-5:], "high"] += 60                    # last candles suddenly huge
    assert not check_regime(CFG, candles)[0]
    assert check_regime(CFG, make_candles(300))[0]


# ---------- today's result ----------
D = datetime(2026, 11, 25)


def deal(hour, profit, entry):
    return {"time": D.replace(hour=hour), "profit": profit, "entry": entry}


def test_day_stats_basic():
    deals = [deal(8, 0, "in"), deal(9, 20, "out"), deal(10, 0, "in"), deal(11, -10, "out")]
    s = calc_day_stats(deals, open_profit=5, day_start=D)
    assert s["closed_profit"] == 10 and s["result"] == 15
    assert s["trades_today"] == 2 and s["losses_in_row"] == 1
    assert s["last_loss_time"] == D.replace(hour=11)


def test_open_trade_counts_toward_target():
    deals = [deal(8, 0, "in"), deal(9, 12, "out")]
    assert calc_day_stats(deals, open_profit=40, day_start=D)["result"] == 52


def test_losses_in_row_resets_after_win():
    deals = [deal(1, -5, "out"), deal(2, -5, "out"), deal(3, 8, "out"), deal(4, -5, "out")]
    assert calc_day_stats(deals, 0, D)["losses_in_row"] == 1


def test_yesterday_is_ignored():
    old = {"time": datetime(2026, 11, 24, 23, 0), "profit": -500, "entry": "out"}
    s = calc_day_stats([old], 0, D)
    assert s["result"] == 0 and s["trades_today"] == 0
