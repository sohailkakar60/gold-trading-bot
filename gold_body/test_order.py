"""BLOCK 1 TEST: open ONE tiny order with SL and TP from code, wait, then close it. DEMO ONLY.

    python test_order.py

Afterwards look in MT5 > Toolbox > History to see the trade.
"""
import time

from agents.config_loader import load_config
from agents.execution_agent import ExecutionAgent
from agents.monitor_agent import MonitorAgent
from agents.risk_agent import build_order


def main():
    cfg = load_config()
    exe = ExecutionAgent(cfg, MonitorAgent(cfg))
    ok, message = exe.connect()
    print("Connect:", message)
    if not ok:
        return
    if not exe.is_demo():
        print("This is a REAL account. Test order cancelled.")
        return

    print("Account:", exe.account())
    symbol = exe.symbol_info()
    print("Symbol :", symbol)                       # check contract_size and volume_min here
    tick = exe.tick()
    print("Prices : bid", tick["bid"], "ask", tick["ask"], "spread", round(tick["ask"] - tick["bid"], 2))

    # a fake BUY signal with ATR = 5 dollars, so SL and TP are 7.5 dollars away
    signal = {"action": "BUY", "atr": 5.0}
    order, reason = build_order(cfg, signal, exe.account()["balance"], symbol, tick["bid"], tick["ask"])
    print("Order  :", order, "|", reason)
    if order is None:
        return

    ok, message = exe.send_order(order)
    print("Send   :", message)
    if not ok:
        return

    print("Waiting 10 seconds, then closing...")
    time.sleep(10)
    exe.close_all()
    print("Done. Open positions left:", exe.positions())
    exe.shutdown()


if __name__ == "__main__":
    main()
