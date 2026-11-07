"""
Crypto paper-trading bot.
Usage (from the crypto folder):
    python main.py once        # one trading cycle (used by the cloud bot)
    python main.py status      # print the accounts and strategy standings
    python main.py sheet DIR   # write the spreadsheet (CSV files) into DIR
"""
import os
import sys

import bot
import journal
import ledger as L
import sheets


def snapshot():
    raw = L.raw_client()
    book = L.load(raw)
    symbols = sorted({h.symbol for h in book.holdings.values()}) or ["BTC/USD"]
    return book, bot.latest_prices(symbols)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "once"
    if cmd == "once":
        bot.run_cycle()
        book, prices = snapshot()
        journal.daily_recap(sheets.summary_lines(book, prices))
    elif cmd == "status":
        book, prices = snapshot()
        text = "\n".join(sheets.summary_lines(book, prices))
        print(text)
        try:
            n = journal.ensure_issue()
            if n:
                print(f"Crypto journal: issue #{n}")
        except Exception as e:
            print(f"(couldn't set up journal issue: {e})")
        summary = os.getenv("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write("\n### Crypto accounts\n" + text + "\n")
    elif cmd == "sheet":
        book, prices = snapshot()
        sheets.write(book, prices, sys.argv[2] if len(sys.argv) > 2 else os.path.join("state", "sheet"))
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
