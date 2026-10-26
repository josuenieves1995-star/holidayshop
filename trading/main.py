"""
Main stock agent.
Usage:
    python main.py            # run on a loop (PC mode)
    python main.py once       # run one cycle now (used by the cloud bot)
    python main.py train      # retrain the model now
    python main.py status     # print the $100 budget and open trades
    python main.py recap      # post the daily recap (only near the close, once per day)
"""
import os
import sys
import time

import broker
import journal
import ledger as ledger_mod
from agent import run_cycle, retrain
from config import ALPACA_MODE, BUDGET
from logger import log_event

CYCLE_MINUTES = 30


def budget_snapshot():
    raw = broker.get_raw_client()
    book = ledger_mod.load(raw)
    prices = {p["symbol"]: float(p["current_price"]) for p in raw.get_all_positions()}
    return book, prices, book.equity(prices)


def print_status():
    book, prices, equity = budget_snapshot()
    lines = [
        f"Mode: {ALPACA_MODE} | Budget: ${BUDGET:.0f} start -> ${equity:.2f} now ({equity - BUDGET:+.2f})",
        f"Cash: ${book.cash:.2f} | Realized P&L: ${book.realized_pnl:+.2f} | "
        f"Day trades (5 days): {book.day_trades_5d}/3 | Main buy bar: {journal.threshold():.0%}",
        f"Open bot trades: {len(book.holdings)}",
    ]
    for sym, h in book.holdings.items():
        px = prices.get(sym, h.avg_price)
        lines.append(f"  [{h.agent}] {sym}: ${h.cost:.2f} @ ${h.avg_price:.2f} -> ${px:.2f} ({px / h.avg_price - 1:+.1%})")
    text = "\n".join(lines)
    print(text)
    try:  # make sure the journal issue exists so it can be subscribed to before the first trade
        n = journal.ensure_issue()
        if n:
            print(f"Trade journal: issue #{n}")
    except Exception as e:
        print(f"(couldn't set up journal issue: {e})")
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("\n### $100 budget\n```\n" + text + "\n```\n")


def maybe_recap():
    """Post the daily recap on the last run before the close."""
    is_open, mins_to_close = broker.market_status(broker.get_client())
    if not is_open or mins_to_close > 40:
        return
    book, _, equity = budget_snapshot()
    journal.daily_recap(equity, book.cash, len(book.holdings), book.day_trades_5d)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"

    if cmd == "train":
        retrain()
    elif cmd == "once":
        run_cycle()
    elif cmd == "status":
        print_status()
    elif cmd == "recap":
        maybe_recap()
    elif cmd == "run":
        log_event(f"Stock agent starting ({ALPACA_MODE} mode). Cycle every {CYCLE_MINUTES} min.")
        while True:
            try:
                run_cycle()
                maybe_recap()
            except Exception as e:
                log_event(f"Cycle error: {e}")
            time.sleep(CYCLE_MINUTES * 60)
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
