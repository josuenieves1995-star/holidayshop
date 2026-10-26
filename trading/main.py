"""
Main stock agent.
Usage:
    python main.py            # run on a loop (PC mode)
    python main.py once       # run one cycle now (used by the cloud bot)
    python main.py train      # retrain the model now
    python main.py status     # print account + positions
"""
import os
import sys
import time

import broker
from agent import run_cycle, retrain
from config import ALPACA_MODE, CYCLE_MINUTES
from logger import log_event


def print_status():
    client = broker.get_client()
    acct = broker.get_account(client)
    positions = broker.get_positions(client)
    lines = [
        f"Mode: {ALPACA_MODE}",
        f"Portfolio value: ${acct['portfolio_value']:,.2f}",
        f"Cash: ${acct['cash']:,.2f}",
        f"Change today: {(acct['equity'] - acct['last_equity']):+,.2f}",
        f"Open positions: {len(positions)}",
    ]
    for sym, pos in positions.items():
        lines.append(
            f"  {sym}: {float(pos.qty):g} @ ${float(pos.avg_entry_price):.2f} "
            f"(P&L ${float(pos.unrealized_pl):+,.2f})"
        )
    text = "\n".join(lines)
    print(text)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("\n### Account\n```\n" + text + "\n```\n")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"

    if cmd == "train":
        retrain()
    elif cmd == "once":
        run_cycle()
    elif cmd == "status":
        print_status()
    elif cmd == "run":
        log_event(f"Stock agent starting ({ALPACA_MODE} mode). Cycle every {CYCLE_MINUTES} min.")
        while True:
            try:
                run_cycle()
            except Exception as e:
                log_event(f"Cycle error: {e}")
            time.sleep(CYCLE_MINUTES * 60)
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
