"""MONITOR AGENT: logs everything, sends alerts, calculates today's result, remembers the peak.

The bot calculates "today's result" from the broker's own trade history (not from a counter in
memory). So if the PC restarts at noon, the numbers are still correct. That is the restart safety.
"""
import csv
import json
import logging
import os
from datetime import datetime

from .config_loader import BASE_DIR

LOG_DIR = os.path.join(BASE_DIR, "logs")
STATE_FILE = os.path.join(LOG_DIR, "state.json")
KILL_FILE = os.path.join(BASE_DIR, "STOP")          # create a file named STOP -> bot stops
DECISIONS_FILE = os.path.join(LOG_DIR, "decisions.csv")
DECISION_COLUMNS = ["time", "candle_time", "action", "confidence", "decision", "reason",
                    "lot", "sl", "tp", "model_version"]


def calc_day_stats(deals, open_profit, day_start):
    """Works out today's numbers. `deals` is a list of dicts:
         {"time": datetime, "profit": float, "entry": "in" or "out"}
       profit already includes commission and swap.
    """
    today = [d for d in deals if d["time"] >= day_start]
    closes = sorted([d for d in today if d["entry"] == "out"], key=lambda d: d["time"])

    closed_profit = sum(d["profit"] for d in closes)
    trades_today = len([d for d in today if d["entry"] == "in"])

    # count losses in a row, starting from the newest closed trade going backwards
    losses_in_row = 0
    for d in reversed(closes):
        if d["profit"] < 0:
            losses_in_row += 1
        else:
            break

    last_loss_time = None
    if closes and closes[-1]["profit"] < 0:
        last_loss_time = closes[-1]["time"]

    return {
        "closed_profit": round(closed_profit, 2),
        "open_profit": round(open_profit, 2),
        "result": round(closed_profit + open_profit, 2),   # closed + floating
        "trades_today": trades_today,
        "losses_in_row": losses_in_row,
        "last_loss_time": last_loss_time,
    }


class MonitorAgent:
    def __init__(self, cfg):
        self.cfg = cfg
        os.makedirs(LOG_DIR, exist_ok=True)
        self.logger = logging.getLogger("goldbot")
        if not self.logger.handlers:
            self.logger.setLevel(logging.INFO)
            fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
            file_handler = logging.FileHandler(os.path.join(LOG_DIR, "bot.log"), encoding="utf-8")
            file_handler.setFormatter(fmt)
            console = logging.StreamHandler()
            console.setFormatter(fmt)
            self.logger.addHandler(file_handler)
            self.logger.addHandler(console)

    # ---------- logging ----------
    def log(self, message):
        self.logger.info(message)

    def log_error(self, message):
        self.logger.error(message)

    def log_decision(self, signal, decision, reason, order=None):
        """One row per candle: what the model said and what we did about it."""
        order = order or {}
        new_file = not os.path.exists(DECISIONS_FILE)
        with open(DECISIONS_FILE, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=DECISION_COLUMNS)
            if new_file:
                writer.writeheader()
            writer.writerow({
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "candle_time": signal.get("time"),
                "action": signal.get("action"),
                "confidence": signal.get("confidence"),
                "decision": decision,            # TRADE, HOLD or BLOCKED
                "reason": reason,
                "lot": order.get("lot"),
                "sl": order.get("sl"),
                "tp": order.get("tp"),
                "model_version": signal.get("model_version"),
            })
        self.log(f"DECISION {decision}: {signal.get('action')} "
                 f"(conf {signal.get('confidence')}) -> {reason}")

    # ---------- alerts ----------
    def alert(self, message):
        """Writes to the log and sends a Telegram message if it is set up."""
        self.logger.warning(f"ALERT: {message}")
        token = self.cfg.get("telegram_token")
        chat_id = self.cfg.get("telegram_chat_id")
        if not token or not chat_id:
            return
        try:
            import requests
            requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          data={"chat_id": chat_id, "text": f"GoldBot: {message}"}, timeout=10)
        except Exception as e:
            self.logger.error(f"Could not send Telegram message: {e}")

    # ---------- kill switch ----------
    def kill_file_exists(self):
        return os.path.exists(KILL_FILE)

    # ---------- saved state (peak equity and the halt flag) ----------
    def load_state(self):
        if os.path.exists(STATE_FILE):
            try:
                with open(STATE_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                self.log_error("state.json is damaged, starting a fresh one")
        return {"peak_equity": 0.0, "halted": False, "halt_reason": ""}

    def save_state(self, state):
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)

    def update_peak(self, equity):
        """Remember the highest equity ever seen. Returns the state."""
        state = self.load_state()
        if equity > state["peak_equity"]:
            state["peak_equity"] = equity
            self.save_state(state)
        return state

    def halt(self, reason):
        """Latch the stop. Only a human can undo it (python main.py --reset-halt)."""
        state = self.load_state()
        state["halted"] = True
        state["halt_reason"] = reason
        self.save_state(state)

    def reset_halt(self, current_equity):
        state = self.load_state()
        state["halted"] = False
        state["halt_reason"] = ""
        state["peak_equity"] = current_equity    # start measuring drawdown from now
        self.save_state(state)
