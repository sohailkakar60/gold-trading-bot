from datetime import datetime, timedelta

import pytest

from tests.helpers import fixed_cfg
from agents.risk_agent import build_order, calc_lot, check_limits, drawdown_percent

CFG = fixed_cfg()
SYMBOL = {"point": 0.01, "digits": 2, "volume_min": 0.01, "volume_max": 100.0, "volume_step": 0.01,
          "tick_value": 1.0, "tick_size": 0.01, "stops_level": 0}   # $100 per 1.00 move per lot
NOW = datetime(2026, 11, 25, 10, 0)


def stats(result=0, trades=0, losses=0, last_loss=None):
    return {"result": result, "trades_today": trades, "losses_in_row": losses, "last_loss_time": last_loss}


# ---------- lot size ----------
def test_lot_size_matches_hand_calculation():
    # balance 10,000, risk 0.5% = $50. SL 5.00 away = $500 loss per lot -> 0.10 lot
    lot, _ = calc_lot(CFG, 10000, 5.0, SYMBOL)
    assert lot == 0.10


def test_lot_always_rounds_down():
    # risk $50, SL 7.00 -> $700 per lot -> 0.0714 lot -> must be 0.07, never 0.08
    lot, _ = calc_lot(CFG, 10000, 7.0, SYMBOL)
    assert lot == 0.07


def test_loss_if_sl_hit_never_more_than_risk():
    for balance in (500, 1234, 10000, 55555):
        for sl in (2.0, 4.4, 7.5, 12.3):
            lot, _ = calc_lot(CFG, balance, sl, SYMBOL)
            if lot is not None and lot > SYMBOL["volume_min"]:
                assert lot * sl * 100 <= balance * CFG["risk_percent"] / 100 + 1e-6


def test_tiny_balance_is_refused():
    lot, reason = calc_lot(CFG, 100, 10.0, SYMBOL)     # min lot would risk $10 = 10% of balance
    assert lot is None and "too small" in reason


def test_risk_is_capped_at_max_risk_percent():
    cfg = dict(CFG, risk_percent=5.0)                  # someone typed 5% by mistake
    lot, _ = calc_lot(cfg, 10000, 5.0, SYMBOL)
    assert lot == 0.20                                 # 1% max = $100 -> 0.20 lot, not 1.00


# ---------- SL and TP ----------
def test_buy_sl_below_tp_above():
    order, _ = build_order(CFG, {"action": "BUY", "atr": 4.0}, 10000, SYMBOL, 2000.0, 2000.3)
    assert order["price"] == 2000.3
    assert order["sl"] == pytest.approx(2000.3 - 1.5 * 4.0)
    assert order["tp"] == pytest.approx(2000.3 + CFG["tp_atr"] * 4.0)


def test_sell_sl_above_tp_below():
    order, _ = build_order(CFG, {"action": "SELL", "atr": 4.0}, 10000, SYMBOL, 2000.0, 2000.3)
    assert order["price"] == 2000.0
    assert order["sl"] == pytest.approx(2000.0 + 1.5 * 4.0)
    assert order["tp"] < order["price"]


def test_no_atr_no_trade():
    order, reason = build_order(CFG, {"action": "BUY", "atr": None}, 10000, SYMBOL, 2000.0, 2000.3)
    assert order is None and "ATR" in reason


def test_hold_signal_gives_no_order():
    order, _ = build_order(CFG, {"action": "HOLD", "atr": 4.0}, 10000, SYMBOL, 2000.0, 2000.3)
    assert order is None


def test_sl_too_close_to_price_refused():
    symbol = dict(SYMBOL, stops_level=1000)            # broker wants 10.00 minimum distance
    order, _ = build_order(CFG, {"action": "BUY", "atr": 4.0}, 10000, symbol, 2000.0, 2000.3)
    assert order is None


# ---------- limits ----------
def test_all_clear():
    assert check_limits(CFG, stats(), 0, 0, NOW)[0] is True


def test_daily_target_blocks():
    ok, reason = check_limits(CFG, stats(result=50), 0, 0, NOW)
    assert not ok and "target" in reason


def test_target_includes_open_trade():
    ok, _ = check_limits(CFG, stats(result=53.2), 0, 0, NOW)     # overshoot is normal
    assert not ok


def test_daily_loss_limit_blocks():
    ok, reason = check_limits(CFG, stats(result=-25), 0, 0, NOW)
    assert not ok and "loss limit" in reason


def test_just_under_limits_still_ok():
    assert check_limits(CFG, stats(result=49.99), 0, 0, NOW)[0]
    assert check_limits(CFG, stats(result=-24.99), 0, 0, NOW)[0]


def test_max_trades_per_day():
    assert not check_limits(CFG, stats(trades=4), 0, 0, NOW)[0]


def test_losses_in_row():
    assert not check_limits(CFG, stats(losses=3), 0, 0, NOW)[0]


def test_max_open_trades():
    assert not check_limits(CFG, stats(), 1, 0, NOW)[0]


def test_drawdown_blocks():
    assert not check_limits(CFG, stats(), 0, 8.0, NOW)[0]


def test_halted_blocks():
    assert not check_limits(CFG, stats(), 0, 0, NOW, halted=True)[0]


def test_cooldown_after_loss():
    just_lost = NOW - timedelta(minutes=30)
    ok, reason = check_limits(CFG, stats(losses=1, last_loss=just_lost), 0, 0, NOW)
    assert not ok and "cooldown" in reason
    long_ago = NOW - timedelta(hours=3)
    assert check_limits(CFG, stats(losses=1, last_loss=long_ago), 0, 0, NOW)[0]


def test_drawdown_percent():
    assert drawdown_percent(920, 1000) == pytest.approx(8.0)
    assert drawdown_percent(1100, 1000) == 0
