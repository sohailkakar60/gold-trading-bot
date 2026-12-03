"""HOW THE AGENTS PROJECT USES THE MODEL (example for your friend).

Install once, from the model project folder:   pip install -e .
Then in the agents project:                    from goldmodel import get_signal

The loop below is the heart of the bot: every time a new H1 candle closes, ask the model,
then pass the answer through Filter -> Risk -> Execution. Windows + MT5 terminal required.
"""
import time

import MetaTrader5 as mt5
import pandas as pd

from goldmodel import get_signal

SYMBOL = "XAUUSD"   # use the exact symbol name from your broker


def get_closed_candles(n=500):
    # position 0 is the candle still forming, so start at 1 to get CLOSED candles only
    rates = mt5.copy_rates_from_pos(SYMBOL, mt5.TIMEFRAME_H1, 1, n)
    return pd.DataFrame(rates).assign(time=lambda d: pd.to_datetime(d["time"], unit="s"))


def main():
    mt5.initialize()
    last_seen = None
    while True:
        candles = get_closed_candles()
        newest = candles["time"].iloc[-1]
        if newest != last_seen:          # a new candle just closed
            last_seen = newest
            signal = get_signal(candles, symbol=SYMBOL)
            print(signal)
            # 1) Filter Agent : spread, news, 4h trend  -> may turn it into HOLD
            # 2) Risk Agent   : lot size, SL = 1.5*signal["atr"], TP = 2*signal["atr"], daily limits
            # 3) Execution    : send the order to MT5 only if the action is still BUY or SELL
            # 4) Monitor      : log the full signal dict, including "reason" and "model_version"
        time.sleep(20)


if __name__ == "__main__":
    main()
