"""
Main stock agent.
Usage:
    python main.py            # run on a loop (PC mode)
    python main.py once       # run one cycle now (used by the cloud bot)
    python main.py news       # run one news-agent cycle now (accounts A61-A84)
    python main.py train      # retrain the model now
    python main.py status     # print the $100 accounts and open trades
    python main.py recap      # post the end-of-day recap (only near the close, once per day)
    python main.py prep       # before the open: refresh the model and post the morning briefing
    python main.py sheet DIR  # write the $100-accounts spreadsheet (CSV files) into DIR
    python main.py evolve     # weekly: promote the best strategy into the weakest group (Mondays)
"""
import os
import sys
import time

import broker
import journal
import ledger as ledger_mod
from agent import run_cycle, retrain
import sheets
from config import ALPACA_MODE, BUDGET, NUM_ACCOUNTS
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
        f"Mode: {ALPACA_MODE} | {NUM_ACCOUNTS} x $100 accounts: ${BUDGET:,.0f} start -> ${equity:,.2f} now "
        f"({equity - BUDGET:+,.2f})",
        f"Cash: ${book.cash:,.2f} | Realized P&L: ${book.realized_pnl:+,.2f} | Main buy bar: {journal.threshold():.0%}",
        f"Open bot trades: {len(book.holdings)}",
    ]
    for acct_id, h in sorted(book.holdings.items()):
        sym = h.symbol
        px = prices.get(sym, h.avg_price)
        lines.append(f"  {h.account} [{h.agent}] {sym}: ${h.cost:.2f} @ ${h.avg_price:.2f} -> ${px:.2f} "
                     f"({px / h.avg_price - 1:+.1%})")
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
            f.write("\n### $100 accounts\n```\n" + text + "\n```\n")


def _positions(book, prices) -> list[tuple]:
    return [(h.account, h.agent, h.symbol, h.cost, prices.get(h.symbol, h.avg_price) / h.avg_price - 1)
            for _, h in sorted(book.holdings.items())]


def maybe_recap():
    """Post the end-of-day recap on the last run before the close."""
    is_open, mins_to_close = broker.market_status(broker.get_client())
    if not is_open or mins_to_close > 40:
        return
    book, prices, equity = budget_snapshot()
    journal.daily_recap(equity, book.cash, _positions(book, prices),
                        sheets.accounts_line(book, prices) + "\n" + sheets.strategies_line(book, prices))


def morning_prep():
    """Before the open: refresh the stock model if due, then post the morning briefing.
    (The penny agent's scan + retrain runs just before this, in its own step.)"""
    import model as ml
    from agent import ensure_model
    from penny.main import load_watchlist

    was_due = ml.needs_retrain(ml.load_meta())
    _, _, meta = ensure_model()
    if meta:
        note = (f"Stock model {'retrained this morning' if was_due else 'trained ' + meta['trained_at'][:10]}; "
                f"backtest: {meta['cv_precision_mean']:.0%} of its buy signals rose vs "
                f"{meta['cv_base_rate']:.0%} for random picks.")
    else:
        note = "Stock model couldn't be trained this morning (data problem) - it will retry."
    journal.unstick_threshold()
    book, prices, equity = budget_snapshot()
    journal.morning_briefing(equity, book.cash, _positions(book, prices),
                             sheets.accounts_line(book, prices) + "\n" + sheets.strategies_line(book, prices),
                             load_watchlist() or [], note)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"

    if cmd == "train":
        retrain()
    elif cmd == "once":
        run_cycle()
    elif cmd == "news":
        import news_agent
        news_agent.run_cycle()
    elif cmd == "status":
        print_status()
    elif cmd == "recap":
        maybe_recap()
    elif cmd == "prep":
        morning_prep()
    elif cmd == "evolve":
        import evolution
        print(evolution.evolve(ledger_mod.load(broker.get_raw_client()), force="force" in sys.argv))
    elif cmd == "sheet":
        book, prices, _ = budget_snapshot()
        sheets.write(book, prices, sys.argv[2] if len(sys.argv) > 2 else os.path.join("state", "sheet"))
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
