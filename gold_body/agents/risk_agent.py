"""RISK AGENT: the guard. It can refuse any trade. It also calculates lot size, SL and TP.

Every function here is plain Python with NO MetaTrader inside, so Member 1's backtester can
call the same functions and the tests can check them without a broker.
"""
import math
from datetime import timedelta


def drawdown_percent(equity, peak_equity):
    """How far equity is below its highest point, in percent."""
    if peak_equity <= 0:
        return 0.0
    return max(0.0, (peak_equity - equity) / peak_equity * 100)


def check_limits(cfg, stats, open_count, drawdown_pct, now, halted=False):
    """The safety checks. Returns (ok, reason). Runs BEFORE the lot size is calculated.

    stats = result of calc_day_stats(): result, trades_today, losses_in_row, last_loss_time
    """
    if halted:
        return False, "bot is halted (drawdown kill switch). A human must reset it"
    if drawdown_pct >= cfg["max_drawdown_percent"]:
        return False, f"drawdown {drawdown_pct:.1f}% reached the limit {cfg['max_drawdown_percent']}%"
    if stats["result"] >= cfg["daily_profit_target"]:
        return False, f"daily target reached: {stats['result']:+.2f}"
    if stats["result"] <= -cfg["daily_loss_limit"]:
        return False, f"daily loss limit reached: {stats['result']:+.2f}"
    if stats["trades_today"] >= cfg["max_trades_per_day"]:
        return False, f"max trades per day reached ({stats['trades_today']})"
    if stats["losses_in_row"] >= cfg["max_losses_in_row"]:
        return False, f"{stats['losses_in_row']} losses in a row, paused for the day"
    if open_count >= cfg["max_open_trades"]:
        return False, f"already {open_count} open trade(s)"

    last_loss = stats["last_loss_time"]
    if last_loss is not None:
        wait_until = last_loss + timedelta(hours=cfg["cooldown_hours_after_loss"])
        if now < wait_until:
            return False, f"cooldown after a loss, waiting until {wait_until:%H:%M}"
    return True, "limits ok"


def calc_lot(cfg, balance, sl_distance, symbol):
    """Lot size from the risk amount.  Returns (lot, reason). lot is None when refused.

    risk money = balance x risk%
    loss per 1 lot if SL is hit = SL distance x (dollars per 1.00 price move per lot)
    lot = risk money / loss per 1 lot
    `symbol` is a dict: tick_value, tick_size, volume_min, volume_max, volume_step
    """
    risk_percent = min(cfg["risk_percent"], cfg["max_risk_percent"])   # never above the max
    risk_money = balance * risk_percent / 100

    # Taken from the broker, so we never guess the contract size (gold: usually 100 oz per lot)
    value_per_price_unit = symbol["tick_value"] / symbol["tick_size"]
    loss_per_lot = sl_distance * value_per_price_unit
    if loss_per_lot <= 0:
        return None, "cannot calculate loss per lot"

    lot = risk_money / loss_per_lot

    step = symbol["volume_step"]
    lot = math.floor(lot / step + 1e-9) * step          # always round DOWN
    lot = round(lot, 8)

    if lot < symbol["volume_min"]:
        # even the smallest lot is more than we wanted to risk. Allow it only if still under the max
        risk_at_min = symbol["volume_min"] * loss_per_lot
        if risk_at_min > balance * cfg["max_risk_percent"] / 100:
            return None, (f"balance too small: minimum lot {symbol['volume_min']} would risk "
                          f"${risk_at_min:.2f} (more than {cfg['max_risk_percent']}% of balance)")
        lot = symbol["volume_min"]

    lot = min(lot, symbol["volume_max"])
    return round(lot, 2), f"risking about ${risk_money:.2f}"


def build_order(cfg, signal, balance, symbol, bid, ask):
    """Turns a BUY/SELL signal into a complete order with lot, SL and TP.
    Returns (order_dict, reason). order_dict is None when refused. No SL means no trade.
    """
    action = signal["action"]
    if action not in ("BUY", "SELL"):
        return None, "not a BUY or SELL signal"

    atr = signal.get("atr")
    if atr is None or atr <= 0:
        return None, "no ATR in the signal, cannot place SL"

    sl_distance = cfg["sl_atr"] * atr
    tp_distance = cfg["tp_atr"] * atr

    # the broker does not accept stops that are too close to the price
    min_distance = symbol["stops_level"] * symbol["point"]
    if sl_distance < min_distance or tp_distance < min_distance:
        return None, "SL or TP closer than the broker's minimum distance"

    if action == "BUY":
        entry = ask
        sl = entry - sl_distance
        tp = entry + tp_distance
    else:
        entry = bid
        sl = entry + sl_distance
        tp = entry - tp_distance

    lot, reason = calc_lot(cfg, balance, sl_distance, symbol)
    if lot is None:
        return None, reason

    digits = symbol["digits"]
    return {
        "action": action,
        "lot": lot,
        "price": round(entry, digits),
        "sl": round(sl, digits),
        "tp": round(tp, digits),
        "risk_note": reason,
    }, "order ready"
