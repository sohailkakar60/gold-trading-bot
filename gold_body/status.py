"""Quick status page in the terminal. Does not trade.     python status.py"""
from agents.config_loader import load_config
from agents.execution_agent import ExecutionAgent
from agents.monitor_agent import MonitorAgent, calc_day_stats
from agents.risk_agent import drawdown_percent


def main():
    cfg = load_config()
    monitor = MonitorAgent(cfg)
    exe = ExecutionAgent(cfg, monitor)
    ok, message = exe.connect()
    if not ok:
        print("Cannot connect:", message)
        return

    account = exe.account()
    state = monitor.load_state()
    now = exe.broker_now()
    positions = exe.positions()
    stats = calc_day_stats(exe.deals_today(now.replace(hour=0, minute=0, second=0, microsecond=0)),
                           sum(p["profit"] for p in positions),
                           now.replace(hour=0, minute=0, second=0, microsecond=0))

    print("\n========== GOLD BOT STATUS ==========")
    print(f"Broker time    : {now}")
    print(f"Balance/Equity : {account['balance']:.2f} / {account['equity']:.2f} {account['currency']}")
    print(f"Drawdown       : {drawdown_percent(account['equity'], state['peak_equity']):.2f}% "
          f"(kill switch at {cfg['max_drawdown_percent']}%)")
    print(f"Halted         : {state['halted']} {state['halt_reason']}")
    print(f"STOP file      : {'YES' if monitor.kill_file_exists() else 'no'}")
    print(f"Today result   : {stats['result']:+.2f}  (target +{cfg['daily_profit_target']}, "
          f"limit -{cfg['daily_loss_limit']})")
    print(f"Trades today   : {stats['trades_today']}/{cfg['max_trades_per_day']}   "
          f"losses in row: {stats['losses_in_row']}/{cfg['max_losses_in_row']}")
    print(f"Open trades    : {len(positions)}")
    for p in positions:
        print(f"   #{p['ticket']} {p['type']} {p['volume']} lot @ {p['price_open']} "
              f"SL {p['sl']} TP {p['tp']} profit {p['profit']:.2f}")
    print("=====================================\n")
    exe.shutdown()


if __name__ == "__main__":
    main()
