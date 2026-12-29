"""
Spreadsheet of the separate $100 accounts, written as CSV files that GitHub shows as
tables (and that open in Google Sheets / Excel):

- strategies.csv   the strategy groups ranked by results - the "which approach works?" answer
- accounts.csv     one row per $100 account: strategy, balance, gain/loss, trades, win rate, status
- trades.csv       every finished trade: account, strategy, when and why it bought and sold, result
- open_trades.csv  trades still open, with their current value
- README.md        a short summary that GitHub shows above the files

The numbers come from the Alpaca order history (via ledger.py), so they are always
complete; the "why" text comes from the journal.
"""
import csv
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import journal
import risk
import strategies
from config import ACCOUNT_START, NUM_ACCOUNTS, SCALE_UP_AT, SCALED_TRADE_PCT, MIN_ORDER, STRATEGY_START
from ledger import Ledger, Account

ET = ZoneInfo("America/New_York")


def _t(dt: datetime | None) -> str:
    return dt.astimezone(ET).strftime("%Y-%m-%d %I:%M %p") if dt else ""


def _pct(x: float) -> str:
    return f"{x:+.2%}"


def _status(book: Ledger, acct: Account, balance: float) -> str:
    if acct.symbol:
        return f"Trading {acct.symbol}"
    if acct.reserved:
        return "Order pending"
    if acct.cash < MIN_ORDER:
        return "Out of money"
    if balance >= SCALE_UP_AT:
        return f"Hit ${SCALE_UP_AT:,.0f} - now trades {SCALED_TRADE_PCT:.0%} of balance"
    return "Waiting for a signal"


def account_rows(book: Ledger, prices: dict) -> list[dict]:
    rows = []
    for acct in book.accounts.values():
        bal = book.account_balance(acct, prices)
        wins = sum(t.pnl > 0 for t in acct.trades)
        n = len(acct.trades)
        rows.append({
            "Account": acct.id,
            "Strategy": strategies.for_account(acct.id).name,
            "Balance": round(bal, 2),
            "Started with": ACCOUNT_START,
            "Gain/Loss $": round(bal - ACCOUNT_START, 2),
            "Gain/Loss %": _pct(bal / ACCOUNT_START - 1),
            "Trades done": n,
            "Wins": wins,
            "Losses": n - wins,
            "Win rate": f"{wins / n:.0%}" if n else "",
            "Best trade": _pct(max(t.pnl_pct for t in acct.trades)) if n else "",
            "Worst trade": _pct(min(t.pnl_pct for t in acct.trades)) if n else "",
            "Max trade size": risk.max_trade(acct),
            "Status": _status(book, acct, bal),
        })
    return rows


def accounts_line(book: Ledger, prices: dict) -> str:
    """One-line summary for the briefing and recap."""
    rows = account_rows(book, prices)
    up = [r for r in rows if r["Gain/Loss $"] > 0.005]
    down = [r for r in rows if r["Gain/Loss $"] < -0.005]
    best = max(rows, key=lambda r: r["Balance"])
    worst = min(rows, key=lambda r: r["Balance"])
    return (f"**$100 accounts:** {len(up)} up, {len(down)} down, {NUM_ACCOUNTS - len(up) - len(down)} even | "
            f"best {best['Account']} ${best['Balance']:.2f} | worst {worst['Account']} ${worst['Balance']:.2f}")


MIN_TRADES_TO_TRUST = 30


def _strategy_label(t) -> str:
    """Group name for a finished trade; trades from before the current test say so."""
    if t.opened_at and t.opened_at.astimezone(ET).date().isoformat() < STRATEGY_START:
        return f"Earlier test (before {STRATEGY_START})"
    if t.opened_at:
        return strategies.name_at(t.account, t.opened_at.astimezone(ET).date().isoformat())
    return strategies.for_account(t.account).name


def strategy_rows(book: Ledger, prices: dict) -> list[dict]:
    """Strategy groups ranked by total profit on trades opened since STRATEGY_START."""
    rows = []
    for st in strategies.STRATEGIES:
        start = max(STRATEGY_START, st.since or "")
        trades = [t for a in st.accounts for t in book.accounts[a].trades
                  if t.opened_at and t.opened_at.astimezone(ET).date().isoformat() >= start]
        n = len(trades)
        wins = sum(t.pnl > 0 for t in trades)
        total = sum(t.pnl for t in trades)
        open_now = [book.holdings[a] for a in st.accounts if a in book.holdings]
        unreal = sum(h.qty * prices.get(h.symbol, h.avg_price) - h.cost for h in open_now)
        rows.append({
            "Rank": 0,
            "Strategy": f"{st.key} {st.name}",
            "Rules": st.describe(),
            "Accounts": f"{st.accounts[0]}-{st.accounts[-1]}",
            "Finished trades": n,
            "Win rate": f"{wins / n:.0%}" if n else "",
            "Avg gain per trade": _pct(sum(t.pnl_pct for t in trades) / n) if n else "",
            "Avg $ per trade": round(total / n, 2) if n else "",
            "Total profit $": round(total, 2),
            "Open trades": len(open_now),
            "Open trades now $": round(unreal, 2),
            "Enough data?": "yes" if n >= MIN_TRADES_TO_TRUST else f"need {MIN_TRADES_TO_TRUST - n} more trades",
            "Rules since": start,
            "_n": n, "_total": total,
        })
    rows.sort(key=lambda r: (r["_n"] > 0, r["_total"]), reverse=True)
    for i, r in enumerate(rows, 1):
        r["Rank"] = i
    return rows


def strategies_line(book: Ledger, prices: dict) -> str:
    rows = [r for r in strategy_rows(book, prices) if r["_n"]]
    if not rows:
        return "**Strategies:** no finished trades under the strategy test yet"
    top, last = rows[0], rows[-1]
    line = (f"**Leading strategy:** {top['Strategy']} - {top['Finished trades']} trades, "
            f"{top['Win rate']} wins, ${top['Total profit $']:+.2f}")
    if last is not top:
        line += f" | trailing: {last['Strategy']} ${last['Total profit $']:+.2f}"
    return line


def _reasons_by_trade() -> dict:
    """(account, symbol) and symbol -> journal rows, to attach the 'why' text to each trade."""
    out: dict = {}
    for r in journal.closed_trades():
        try:
            r["_exit"] = datetime.fromisoformat(r["exit_time"])
        except (KeyError, ValueError):
            continue
        out.setdefault((r.get("account", ""), r["symbol"]), []).append(r)
        out.setdefault(r["symbol"], []).append(r)
    return out


def _why_for(why: dict, t) -> dict:
    """The journal row for this trade: same account and stock, sold closest in time.
    (An account can trade the same stock more than once a day.)"""
    rows = why.get((t.account, t.symbol)) or why.get(t.symbol) or []
    rows = [r for r in rows if abs((r["_exit"] - t.closed_at).total_seconds()) < 3 * 3600]
    return min(rows, key=lambda r: abs((r["_exit"] - t.closed_at).total_seconds()), default={})


def write(book: Ledger, prices: dict, out_dir: str):
    os.makedirs(out_dir, exist_ok=True)
    # Promoted rules travel with the spreadsheet to the trading-data branch, where each run
    # picks them up again.
    if os.path.exists(strategies.EVOLUTION_PATH):
        import shutil
        shutil.copy(strategies.EVOLUTION_PATH, os.path.join(out_dir, "evolution.json"))

    accounts = account_rows(book, prices)
    total_bal = sum(r["Balance"] for r in accounts)
    total_n = sum(r["Trades done"] for r in accounts)
    total_w = sum(r["Wins"] for r in accounts)
    accounts.append({
        "Account": "TOTAL", "Strategy": "", "Balance": round(total_bal, 2),
        "Started with": ACCOUNT_START * NUM_ACCOUNTS,
        "Gain/Loss $": round(total_bal - ACCOUNT_START * NUM_ACCOUNTS, 2),
        "Gain/Loss %": _pct(total_bal / (ACCOUNT_START * NUM_ACCOUNTS) - 1),
        "Trades done": total_n, "Wins": total_w, "Losses": total_n - total_w,
        "Win rate": f"{total_w / total_n:.0%}" if total_n else "",
        "Best trade": "", "Worst trade": "", "Max trade size": "", "Status": "",
    })
    _write_csv(os.path.join(out_dir, "accounts.csv"), accounts)

    ranked = strategy_rows(book, prices)
    cols = [c for c in ranked[0] if not c.startswith("_")] if ranked else []
    _write_csv(os.path.join(out_dir, "strategies.csv"),
               [{c: r[c] for c in cols} for r in ranked], cols)

    why = _reasons_by_trade()
    trades = []
    for t in book.closed:
        j = _why_for(why, t)
        trades.append({
            "Account": t.account, "Strategy": _strategy_label(t),
            "Bot": t.agent, "Symbol": t.symbol,
            "Bought": _t(t.opened_at), "$ in": round(t.cost, 2),
            "Buy price": round(t.cost / t.qty, 4) if t.qty else "",
            "Sold": _t(t.closed_at), "$ out": round(t.proceeds, 2),
            "Sell price": round(t.proceeds / t.qty, 4) if t.qty else "",
            "Gain/Loss $": round(t.pnl, 2), "Gain/Loss %": _pct(t.pnl_pct),
            "Held (hours)": round((t.closed_at - t.opened_at).total_seconds() / 3600, 1) if t.opened_at else "",
            "Account balance after": round(t.balance_after, 2),
            "Why bought": j.get("entry_reason", ""), "Why sold": j.get("exit_reason", ""),
        })
    trades.reverse()  # newest first
    _write_csv(os.path.join(out_dir, "trades.csv"), trades, [
        "Account", "Strategy", "Bot", "Symbol", "Bought", "$ in", "Buy price", "Sold", "$ out", "Sell price",
        "Gain/Loss $", "Gain/Loss %", "Held (hours)", "Account balance after", "Why bought", "Why sold",
    ])

    opens = []
    for _, h in sorted(book.holdings.items()):
        sym = h.symbol
        px = prices.get(sym, h.avg_price)
        opens.append({
            "Account": h.account, "Strategy": strategies.name_at(
                h.account, h.opened_at.astimezone(ET).date().isoformat()) if h.opened_at else strategies.for_account(h.account).name,
            "Bot": h.agent, "Symbol": sym, "Bought": _t(h.opened_at),
            "$ in": round(h.cost, 2), "Buy price": round(h.avg_price, 4), "Price now": round(px, 4),
            "Value now": round(h.qty * px, 2), "Change": _pct(px / h.avg_price - 1),
            "Why bought": journal.open_entry(h.account, sym).get("entry_reason", ""),
        })
    _write_csv(os.path.join(out_dir, "open_trades.csv"), opens, [
        "Account", "Strategy", "Bot", "Symbol", "Bought", "$ in", "Buy price", "Price now", "Value now", "Change", "Why bought",
    ])

    with open(os.path.join(out_dir, "README.md"), "w", encoding="utf-8") as f:
        f.write(
            f"# $100 accounts - updated {datetime.now(ET):%a %b %d, %I:%M %p ET}\n\n"
            f"{strategies_line(book, prices)}\n\n"
            f"{accounts_line(book, prices)}\n\n"
            f"All {NUM_ACCOUNTS} accounts together: **${total_bal:,.2f}** "
            f"({total_bal - ACCOUNT_START * NUM_ACCOUNTS:+,.2f}) | {total_n} finished trades"
            + (f", {total_w / total_n:.0%} winners" if total_n else "") + "\n\n"
            "- [strategies.csv](strategies.csv): **strategy groups ranked by profit** "
            f"(trades opened since {STRATEGY_START}; trust a result after {MIN_TRADES_TO_TRUST}+ trades)\n"
            "- [accounts.csv](accounts.csv): one row per $100 account\n"
            "- [trades.csv](trades.csv): every finished trade, newest first\n"
            "- [open_trades.csv](open_trades.csv): trades still open\n\n"
            f"Each account starts with $100 and trades all its money, but never more than $100 per "
            f"trade, until it grows to ${SCALE_UP_AT:,.0f}. From then on a trade can use "
            f"{SCALED_TRADE_PCT:.0%} of the account (at least $100).\n"
            + _promotions_md()
        )


def _promotions_md() -> str:
    """Strategy promotions so far (evolution.py)."""
    hist = strategies.load_evolution().get("history", [])
    lines = ["", "## Strategy promotions",
             "Every Monday, if the best group has 30+ trades and beats its control (M0 regular / Q0 penny), the weakest "
             "group copies its rules with one tweak."]
    if not hist:
        lines.append("- none yet")
    for h in reversed(hist):
        lines.append(f"- {h['date']}: {h['replaced']} became **{h['new_name']}** "
                     f"(winner {h['best']} {h['best_avg']:+.2%} avg over {h['best_trades']} trades; "
                     f"{h['replaced']} had {h['replaced_avg']:+.2%})")
    return "\n".join(lines) + "\n"


def _write_csv(path: str, rows: list[dict], columns: list[str] | None = None):
    columns = columns or (list(rows[0].keys()) if rows else [])
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        w.writerows(rows)
