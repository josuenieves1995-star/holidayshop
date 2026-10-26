import csv
import os
from datetime import datetime

from config import STATE_DIR

_HEADERS = ["timestamp", "symbol", "action", "qty", "price", "confidence", "pnl", "note"]


class Logger:
    """Writes trades to a CSV and events to a log file (and the GitHub run summary in the cloud)."""

    def __init__(self, trades_file: str, events_file: str):
        self.trades_path = os.path.join(STATE_DIR, trades_file)
        self.events_path = os.path.join(STATE_DIR, events_file)

    def log_trade(self, symbol, action, qty, price, confidence=0.0, pnl=0.0, note=""):
        new = not os.path.exists(self.trades_path)
        with open(self.trades_path, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(_HEADERS)
            w.writerow([
                datetime.now().isoformat(timespec="seconds"), symbol, action, round(float(qty), 6),
                round(price, 4), round(confidence, 4), round(pnl, 2), note,
            ])

    def log_event(self, msg: str):
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{ts}] {msg}"
        print(line, flush=True)
        with open(self.events_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        summary = os.getenv("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write(f"- {msg}\n")


_main = Logger("trades.csv", "agent.log")
log_trade = _main.log_trade
log_event = _main.log_event
