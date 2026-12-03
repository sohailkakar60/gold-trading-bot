"""Runs the real Bot code against the FakeExecution broker. Covers the chaos-test ideas."""
from datetime import datetime

import pytest

import agents.monitor_agent as mon
from tests.helpers import fixed_cfg
from agents.config_loader import load_config  # noqa
from agents.monitor_agent import MonitorAgent
from main import Bot
from tests.fake_exe import FakeExecution, make_candles


@pytest.fixture
def setup(tmp_path, monkeypatch):
    # keep logs and the STOP file inside a temp folder so tests never touch real files
    monkeypatch.setattr(mon, "LOG_DIR", str(tmp_path))
    monkeypatch.setattr(mon, "STATE_FILE", str(tmp_path / "state.json"))
    monkeypatch.setattr(mon, "KILL_FILE", str(tmp_path / "STOP"))
    monkeypatch.setattr(mon, "DECISIONS_FILE", str(tmp_path / "decisions.csv"))
    cfg = fixed_cfg()
    cfg.update(use_h4_filter=False, telegram_token="", news_times=[])
    exe = FakeExecution()
    exe.h1 = make_candles(500)

    def buy_signal(candles):
        return {"symbol": "XAUUSD", "action": "BUY", "confidence": 0.9, "price": 2000.0, "atr": 4.0,
                "time": "t", "model_version": "x", "reason": "ok"}

    monitor = MonitorAgent(cfg)
    bot = Bot(cfg, exe, monitor, buy_signal)
    return cfg, exe, monitor, bot, tmp_path


def test_normal_trade_is_sent_with_sl_and_tp(setup):
    cfg, exe, monitor, bot, _ = setup
    bot.on_new_candle()
    assert len(exe.sent_orders) == 1
    o = exe.sent_orders[0]
    assert o["sl"] and o["tp"] and o["lot"] > 0


def test_hold_signal_sends_nothing(setup):
    cfg, exe, monitor, bot, _ = setup
    bot.signal_fn = lambda c: {"symbol": "XAUUSD", "action": "HOLD", "confidence": 0.5, "price": 1,
                               "atr": 4, "time": "t", "model_version": "x", "reason": "low conf"}
    bot.on_new_candle()
    assert exe.sent_orders == []


def test_second_trade_blocked_when_one_is_open(setup):
    cfg, exe, monitor, bot, _ = setup
    bot.on_new_candle()
    bot.on_new_candle()
    assert len(exe.sent_orders) == 1


def test_daily_target_blocks_new_trade_and_sends_alert(setup):
    cfg, exe, monitor, bot, _ = setup
    exe.deals = [{"time": exe.now.replace(hour=8), "profit": 55.0, "entry": "out"}]
    bot.on_new_candle()
    assert exe.sent_orders == []
    alerts = []
    monitor.alert = alerts.append
    assert bot.safety_checks() == "ok"
    assert any("Daily target reached" in a for a in alerts)
    bot.safety_checks()                              # second loop: message must NOT repeat
    assert len([a for a in alerts if "Daily target" in a]) == 1


def test_target_close_all_option(setup):
    cfg, exe, monitor, bot, _ = setup
    cfg["on_target_hit"] = "close_all"
    exe.open = [{"ticket": 1, "type": "BUY", "volume": 0.1, "price_open": 2000, "sl": 1990,
                 "tp": 2010, "profit": 60.0}]
    bot.safety_checks()
    assert exe.closed_all == 1


def test_daily_loss_limit_blocks(setup):
    cfg, exe, monitor, bot, _ = setup
    exe.deals = [{"time": exe.now.replace(hour=6), "profit": -26.0, "entry": "out"}]
    bot.on_new_candle()
    assert exe.sent_orders == []


def test_wide_spread_blocks(setup):
    cfg, exe, monitor, bot, _ = setup
    exe.ask = exe.bid + 3.0
    bot.on_new_candle()
    assert exe.sent_orders == []


def test_kill_file_stops_bot(setup):
    cfg, exe, monitor, bot, tmp = setup
    (tmp / "STOP").write_text("x")
    assert bot.safety_checks() == "stop"


def test_connection_lost_does_nothing_then_stops(setup):
    cfg, exe, monitor, bot, _ = setup
    exe.connected = False
    for _ in range(cfg["max_connection_failures"] - 1):
        assert bot.safety_checks() == "skip"
    assert bot.safety_checks() == "stop"
    assert exe.sent_orders == []
    assert exe.connect_calls >= 1                    # it tried to reconnect


def test_drawdown_kill_switch_latches(setup):
    cfg, exe, monitor, bot, _ = setup
    bot.safety_checks()                              # peak = 1000
    exe.equity = 900                                 # -10%
    assert bot.safety_checks() == "stop"
    assert exe.closed_all == 1
    assert monitor.load_state()["halted"] is True
    assert bot.safety_checks() == "stop"             # stays stopped even if equity recovers
    exe.equity = 1000
    assert bot.safety_checks() == "stop"


def test_reset_halt_by_human(setup):
    cfg, exe, monitor, bot, _ = setup
    monitor.halt("test")
    monitor.reset_halt(900)
    assert monitor.load_state()["halted"] is False
    assert bot.safety_checks() == "ok"


def test_friday_close(setup):
    cfg, exe, monitor, bot, _ = setup
    exe.now = datetime(2026, 11, 27, 22, 30)
    exe.open = [{"ticket": 1, "type": "BUY", "volume": 0.1, "price_open": 2000, "sl": 1990,
                 "tp": 2010, "profit": 1.0}]
    bot.safety_checks()
    assert exe.closed_all == 1


def test_break_even_moves_sl_but_never_widens(setup):
    cfg, exe, monitor, bot, _ = setup
    cfg["break_even_at_r"] = 1.0
    exe.open = [{"ticket": 1, "type": "BUY", "volume": 0.1, "price_open": 2000.0, "sl": 1994.0,
                 "tp": 2009.0, "profit": 0}]
    exe.bid = 2006.5                                 # moved 6.5 > risk 6.0
    bot.manage_open_trades()
    assert exe.open[0]["sl"] == 2000.0


def test_decision_log_written(setup):
    cfg, exe, monitor, bot, tmp = setup
    bot.on_new_candle()
    text = (tmp / "decisions.csv").read_text()
    assert "TRADE" in text and "candle_time" in text


def test_fast_test_mode_trades_without_waiting_for_candle(setup, monkeypatch):
    import main as main_module
    cfg, exe, monitor, bot, tmp = setup
    cfg["test_candle_seconds"] = 0.001
    calls = {"n": 0}

    def fake_sleep(_):
        calls["n"] += 1
        if calls["n"] >= 3:                         # stop the loop after 3 rounds
            (tmp / "STOP").write_text("x")
    monkeypatch.setattr(main_module.time, "sleep", fake_sleep)
    bot.run()
    assert len(exe.sent_orders) == 1                # one trade, then blocked by max_open_trades


def test_stale_prices_do_nothing(setup):
    cfg, exe, monitor, bot, _ = setup
    exe.fresh = False
    assert bot.safety_checks() == "skip"
    exe.fresh = True
    assert bot.safety_checks() == "ok"             # works again once prices are live
