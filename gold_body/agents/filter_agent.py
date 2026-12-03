"""FILTER AGENT: says "not now" when conditions are bad. Every check returns (ok, reason).
All times are BROKER time. No MetaTrader inside, so it is easy to test.
"""
from datetime import datetime, timedelta

from .indicators import atr_series, sma


def check_confidence(cfg, signal):
    if signal["confidence"] < cfg["min_confidence"]:
        return False, f"confidence {signal['confidence']:.2f} is below {cfg['min_confidence']}"
    return True, "ok"


def check_h4_trend(cfg, signal, h4_candles):
    """BUY only if H4 price is above its average (uptrend). SELL only if below (downtrend)."""
    if not cfg["use_h4_filter"]:
        return True, "H4 filter off"
    period = cfg["h4_sma_period"]
    if h4_candles is None or len(h4_candles) < period + 1:
        return False, "not enough H4 candles to check the trend"
    average = sma(h4_candles["close"], period).iloc[-1]
    last_close = h4_candles["close"].iloc[-1]
    trend = "UP" if last_close > average else "DOWN"
    if signal["action"] == "BUY" and trend != "UP":
        return False, "H4 trend is DOWN, disagrees with BUY"
    if signal["action"] == "SELL" and trend != "DOWN":
        return False, "H4 trend is UP, disagrees with SELL"
    return True, f"H4 trend {trend} agrees"


def check_spread(cfg, bid, ask):
    spread = ask - bid
    if spread > cfg["max_spread_price"]:
        return False, f"spread {spread:.2f} is wider than {cfg['max_spread_price']}"
    return True, "ok"


def check_regime(cfg, h1_candles):
    """Skip when the market is far wilder or far quieter than usual."""
    atr = atr_series(h1_candles, 14).dropna()
    if len(atr) < 50:
        return False, "not enough candles to judge volatility"
    ratio = atr.iloc[-1] / atr.tail(100).mean()
    if ratio > cfg["max_atr_ratio"]:
        return False, f"market too wild (ATR ratio {ratio:.2f})"
    if ratio < cfg["min_atr_ratio"]:
        return False, f"market too quiet (ATR ratio {ratio:.2f})"
    return True, "ok"


def check_news(cfg, now):
    for text in cfg["news_times"]:
        news_time = datetime.strptime(str(text), "%Y-%m-%d %H:%M")
        start = news_time - timedelta(minutes=cfg["news_minutes_before"])
        end = news_time + timedelta(minutes=cfg["news_minutes_after"])
        if start <= now <= end:
            return False, f"news window around {news_time:%Y-%m-%d %H:%M}"
    return True, "ok"


def check_time(cfg, now):
    """No trading on weekends, at rollover, or late on Friday."""
    if now.weekday() >= 5:                       # 5 = Saturday, 6 = Sunday
        return False, "weekend"
    if now.hour in cfg["avoid_hours"]:
        return False, f"rollover hour {now.hour}:00"
    if now.weekday() == 4 and now.hour >= cfg["friday_last_entry_hour"]:
        return False, "too late on Friday"
    return True, "ok"


def run_filters(cfg, signal, h1_candles, h4_candles, bid, ask, now):
    """Runs every check. The first failure stops everything. Returns (ok, reason)."""
    checks = [
        check_confidence(cfg, signal),
        check_time(cfg, now),
        check_news(cfg, now),
        check_spread(cfg, bid, ask),
        check_regime(cfg, h1_candles),
        check_h4_trend(cfg, signal, h4_candles),
    ]
    for ok, reason in checks:
        if not ok:
            return False, reason
    return True, "all filters passed"
