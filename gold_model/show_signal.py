"""Shows what the model says RIGHT NOW. It does NOT trade. Use it to demonstrate your model.

    python show_signal.py

It takes the latest closed hourly gold candles (live from Yahoo if the internet works,
otherwise the end of your saved CSV), asks the model, and prints the answer, the same
answer your friend's agents will receive.
"""
from goldmodel import get_signal
from goldmodel.config import load_config
from goldmodel.features import load_candles


def main():
    cfg = load_config()
    try:
        from goldmodel.download_yahoo import fetch
        candles = fetch("GC=F", "1h", "120d")
        source = "Yahoo Finance, live, last 120 days of hourly candles"
    except Exception as e:
        print(f"(Could not download live data: {e})")
        candles = load_candles(cfg["data_csv"]).tail(2500).reset_index()
        source = "your saved CSV, last 2500 candles"

    s = get_signal(candles)
    print("\n================ MODEL SIGNAL (no trade is placed) ================")
    print(f"Data used     : {source}")
    print(f"Last candle   : {s['time']}")
    print(f"Gold price    : {s['price']}")
    print(f"MODEL SAYS    : {s['action']}   (confidence {s['confidence']:.0%})")
    print(f"Reason        : {s['reason']}")
    print(f"Model version : {s['model_version']}")
    if s["action"] in ("BUY", "SELL") and s["atr"]:
        d = 1 if s["action"] == "BUY" else -1
        sl = s["price"] - d * cfg["sl_atr"] * s["atr"]
        tp = s["price"] + d * cfg["tp_atr"] * s["atr"]
        print("\nIf the agents followed this signal, the Risk Agent would set:")
        print(f"  Stop Loss   : {sl:.2f}   ({cfg['sl_atr']} x ATR = {cfg['sl_atr'] * s['atr']:.2f} away)")
        print(f"  Take Profit : {tp:.2f}   ({cfg['tp_atr']} x ATR = {cfg['tp_atr'] * s['atr']:.2f} away)")
    elif s["action"] == "HOLD":
        print("\nHOLD means: do nothing this hour. That is a valid decision.")
    print("====================================================================\n")


if __name__ == "__main__":
    main()
