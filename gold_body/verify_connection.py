"""Checks that the BRAIN (teammate's model) and the BODY (our agents) really work together.
No MT5 needed. It takes real candles from the model's own data file, asks the REAL model for
signals, and sends them through the REAL Bot (Filter, Risk, Execution) with a pretend broker.

    python verify_connection.py
"""
import copy
import json
import os
import tempfile
from datetime import datetime

import pandas as pd

import agents.monitor_agent as mon
from agents.config_loader import load_config
from agents.monitor_agent import MonitorAgent
from main import Bot
from signal_provider import make_signal_fn
from tests.fake_exe import FakeExecution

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


def run():
    import goldmodel
    from goldmodel import get_signal

    model_dir = os.path.dirname(os.path.dirname(goldmodel.__file__))
    with open(os.path.join(model_dir, "models", "meta.json"), encoding="utf-8") as f:
        meta = json.load(f)
    cfg = load_config()
    print(f"\nBrain folder: {model_dir}")
    print(f"Model version: {meta['version']}\n")

    print("--- 1. Settings of Brain and Body agree ---")
    check("SL distance matches (sl_atr)", lambda: need(
        abs(meta["sl_atr"] - cfg["sl_atr"]) < 1e-9, f"model {meta['sl_atr']} vs body {cfg['sl_atr']}") or f"both {cfg['sl_atr']}")
    check("TP distance matches (tp_atr)", lambda: need(
        abs(meta["tp_atr"] - cfg["tp_atr"]) < 1e-9, f"model {meta['tp_atr']} vs body {cfg['tp_atr']}") or f"both {cfg['tp_atr']}")
    check("Body confidence is not looser than the model's", lambda: need(
        cfg["min_confidence"] >= meta["confidence_threshold"] - 1e-9,
        f"body {cfg['min_confidence']} < model {meta['confidence_threshold']}") or f"body {cfg['min_confidence']}, model {meta['confidence_threshold']}")

    # real candles from the model's own data file, in the same column names MT5 gives
    df = pd.read_csv(os.path.join(model_dir, "data", "XAUUSD_H1.csv")).rename(
        columns={"timestamps": "time", "volume": "tick_volume"})
    df["time"] = pd.to_datetime(df["time"])

    def window(i):
        return df.iloc[i - 499:i + 1].reset_index(drop=True)

    print("\n--- 2. The Brain answers in the format the Body expects ---")
    box = {}

    def contract():
        s = get_signal(window(len(df) - 1))
        for key in ("symbol", "action", "confidence", "price", "atr", "time", "model_version", "reason"):
            need(key in s, f"signal is missing '{key}'")
        need(s["action"] in ("BUY", "SELL", "HOLD"), "bad action")
        box["last"] = s
        return f"{s['action']} conf {s['confidence']} ({s['model_version']})"
    check("signal has all 8 fields", contract)

    def find_signals():
        found = {}
        for i in range(len(df) - 1, 600, -2):
            s = get_signal(window(i))
            if s["action"] in ("BUY", "SELL") and s["action"] not in found:
                found[s["action"]] = (i, s)
            if len(found) == 2:
                break
        need(found, "the model gave no BUY or SELL in the recent data (unusual)")
        box["found"] = found
        return "found " + ", ".join(f"{a} at {df['time'].iloc[v[0]]}" for a, v in found.items())
    check("model produces real BUY/SELL signals on history", find_signals)

    # ---- pretend broker that serves those historical candles ----
    tmp = tempfile.mkdtemp(prefix="goldbot_verify_")
    mon.LOG_DIR = tmp
    mon.STATE_FILE = os.path.join(tmp, "state.json")
    mon.KILL_FILE = os.path.join(tmp, "STOP")
    mon.DECISIONS_FILE = os.path.join(tmp, "decisions.csv")

    def make_bot(i, **changes):
        c = copy.deepcopy(cfg)
        c.update(signal_source="model", telegram_token="", telegram_chat_id="", news_times=[])
        c.update(changes)
        exe = FakeExecution(now=datetime(2026, 12, 2, 10, 0), balance=100000.0)
        w = window(i)
        exe.h1 = w
        h4 = df.iloc[:i + 1].set_index("time")[["open", "high", "low", "close"]].resample(
            "4h", label="left", closed="left").agg({"open": "first", "high": "max", "low": "min",
                                                  "close": "last"}).dropna().reset_index()
        exe.h4 = h4.iloc[:-1].tail(120)               # only COMPLETED 4-hour candles
        exe.bid, exe.ask = float(w["close"].iloc[-1]), float(w["close"].iloc[-1]) + 0.15
        monitor = MonitorAgent(c)
        monitor.alert = lambda m: None
        return Bot(c, exe, monitor, make_signal_fn(c)), exe

    def last_line():
        with open(mon.DECISIONS_FILE, encoding="utf-8") as f:
            return f.read().strip().splitlines()[-1]

    print("\n--- 3. Brain signal goes through the Body ---")

    def hold_path():
        bot, exe = make_bot(len(df) - 1)
        s = box["last"]
        if s["action"] != "HOLD":
            return "skipped (latest candle is not a HOLD)"
        bot.on_new_candle()
        need(exe.sent_orders == [] and "HOLD" in last_line(), last_line())
        return "HOLD -> no order, logged"
    check("HOLD signal sends nothing", hold_path)

    for action in ("BUY", "SELL"):
        def normal_path(action=action):
            if action not in box["found"]:
                return f"skipped (no {action} found)"
            i, _ = box["found"][action]
            bot, exe = make_bot(i)
            bot.on_new_candle()
            line = last_line()
            need(("TRADE" in line) or ("BLOCKED" in line), line)
            reason = line.split(",")[5] if "BLOCKED" in line else "trade placed"
            return f"{action} with the real default rules -> {'BLOCKED: ' + reason.strip(chr(34)) if 'BLOCKED' in line else 'TRADE placed'}"
        check(f"{action} goes through all default Body rules", normal_path)

        def forced_path(action=action):
            if action not in box["found"]:
                return f"skipped (no {action} found)"
            i, s = box["found"][action]
            bot, exe = make_bot(i, use_h4_filter=False, avoid_hours=[], friday_last_entry_hour=99,
                                max_atr_ratio=1000, min_atr_ratio=0)
            bot.on_new_candle()
            need(len(exe.sent_orders) == 1, "no order was created: " + last_line())
            o = exe.sent_orders[0]
            atr = s["atr"]
            sl_dist, tp_dist = abs(o["price"] - o["sl"]), abs(o["tp"] - o["price"])
            need(o["action"] == action, "wrong direction")
            need(abs(sl_dist - cfg["sl_atr"] * atr) < 0.02, f"SL distance {sl_dist:.2f} is not {cfg['sl_atr']} x ATR")
            need(abs(tp_dist - cfg["tp_atr"] * atr) < 0.02, f"TP distance {tp_dist:.2f} is not {cfg['tp_atr']} x ATR")
            if action == "BUY":
                need(o["sl"] < o["price"] < o["tp"], "SL/TP on the wrong side")
            else:
                need(o["tp"] < o["price"] < o["sl"], "SL/TP on the wrong side")
            loss = o["lot"] * sl_dist * 100
            need(loss <= 100000 * cfg["max_risk_percent"] / 100, f"risk ${loss:.2f} too big")
            return (f"{action} lot {o['lot']}, SL {o['sl']}, TP {o['tp']} (ATR {atr:.2f}, "
                    f"loss if SL hit ${loss:.2f})")
        check(f"{action} becomes a correct order (filters relaxed)", forced_path)

    passed = sum(results)
    print(f"\nRESULT: {passed}/{len(results)} passed")
    return passed == len(results)


if __name__ == "__main__":
    run()
