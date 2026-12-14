"""
Crypto spreadsheet (CSV files GitHub shows as tables), saved to trading-data/crypto/:

- strategies.csv   scalping groups ranked by average gain per trade (after fees)
- accounts.csv     one row per $100 account
- trades.csv       every finished trade with when/why it bought and sold
- open_trades.csv  trades still open
All figures include the 0.25% fee per buy and per sell.
"""
import csv
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import journal
import strategies
from config import ACCOUNT_START, NUM_ACCOUNTS, STRATEGY_START, FEE, ACCOUNT_RESETS
from ledger import Ledger

ET = ZoneInfo("America/New_York")
MIN_TRADES = 30


def _t(dt):
    return dt.astimezone(ET).strftime("%Y-%m-%d %I:%M %p") if dt else ""


def _pct(x: float) -> str:
    return f"{x:+.2%}"


def _group_return(book: Ledger, st, prices: dict) -> float:
    start = ACCOUNT_START * len(st.accounts)
    return sum(book.balance(book.accounts[a], prices) for a in st.accounts) / start - 1


def strategy_rows(book: Ledger, prices: dict) -> list[dict]:
    rows = []
    for st in strategies.STRATEGIES:
        trades = [t for a in st.accounts for t in book.accounts[a].trades
                  if t.opened_at and t.opened_at.astimezone(ET).date().isoformat() >= STRATEGY_START]
        n, wins = len(trades), sum(t.pnl > 0 for t in trades)
        total = sum(t.pnl for t in trades)
        avg = sum(t.pnl_pct for t in trades) / n if n else 0.0
        if n < MIN_TRADES:
            verdict = f"too early ({n}/{MIN_TRADES} trades)"
        elif total > 0:
            verdict = "YES - profitable after fees"
        else:
            verdict = "no - losing money"
        rows.append({
            "Rank": 0, "Strategy": st.name, "Rules": st.describe(),
            "Account": st.account,
            "Group return": _pct(_group_return(book, st, prices)),
            "Finished trades": n, "Win rate": f"{wins / n:.0%}" if n else "",
            "Avg gain per trade": _pct(avg) if n else "",
            "Take profits": sum(1 for t in trades if t.auto_exit),
            "Total profit $": round(total, 2),
            "Open now": "yes" if st.account in book.holdings else "",
            "Edge?": verdict, "_score": avg if n else -1.0,
        })
    rows.sort(key=lambda r: r["_score"], reverse=True)
    for i, r in enumerate(rows, 1):
        r["Rank"] = i
    return rows


def account_rows(book: Ledger, prices: dict) -> list[dict]:
    """One row per $100 account, each tracked on its own."""
    rows = []
    for a in book.accounts.values():
        bal = book.balance(a, prices)
        n, wins = len(a.trades), sum(t.pnl > 0 for t in a.trades)
        h = book.holdings.get(a.id)
        if h:
            px = prices.get(h.symbol, h.avg_price)
            status = f"Holding {h.symbol} ({h.value(px) / h.cost - 1:+.2%})"
        else:
            status = "Order pending" if a.reserved else "Waiting for a signal"
        rows.append({
            "Account": a.id, "Rule": strategies.for_account(a.id).name, "Balance": round(bal, 2),
            "Started with": ACCOUNT_START, "Gain/Loss $": round(bal - ACCOUNT_START, 2),
            "Gain/Loss %": _pct(bal / ACCOUNT_START - 1),
            "Trades done": n, "Wins": wins, "Losses": n - wins,
            "Win rate": f"{wins / n:.0%}" if n else "",
            "Best trade": _pct(max(t.pnl_pct for t in a.trades)) if n else "",
            "Worst trade": _pct(min(t.pnl_pct for t in a.trades)) if n else "",
            "Status": status + (f" | fresh $100 start {ACCOUNT_RESETS[a.id][:10]} after a bookkeeping bug"
                                if a.id in ACCOUNT_RESETS else ""),
        })
    return rows


def learning_lines() -> list[str]:
    """Signal vs fallback plays, and each rule family, from the journal."""
    rows = [r for r in journal.closed_trades() if (r.get("entry_time") or "")[:10] >= STRATEGY_START]

    def stat(label, rs):
        if not rs:
            return f"- {label}: no plays yet"
        pnl = [float(r["pnl_pct"]) for r in rs]
        return (f"- {label}: {len(rs)} plays, {sum(p > 0 for p in pnl) / len(rs):.0%} wins, "
                f"{sum(pnl) / len(rs):+.2%} avg")

    met = [r for r in rows if r.get("entry_reason", "").startswith("trigger met")]
    fallback = [r for r in rows if r.get("entry_reason", "").startswith("trigger not met")]
    out = [stat("Trigger met", met), stat("Trigger not met (closest coin)", fallback)]
    for width in ("-1.0%", "-1.5%", "-2.0%", "-2.5%", "-3.0%", "-4.0%"):   # how wide the stop should be
        out.append(stat(f"Stop {width}", [r for r in rows if f"/{width}" in r.get("strategy", "")]))
    out.append(stat("Coin specialists (C31-C54)", [r for r in rows if " only · " in r.get("strategy", "")]))
    for fam in ("momentum", "dip", "strength", "news", "market news"):
        out.append(stat(fam.capitalize(), [r for r in rows if f"- {fam}:" in r.get("entry_reason", "")
                                           or (r.get("entry_reason", "").startswith("trigger not met")
                                               and fam in r.get("strategy", "").lower())]))
    return out


def brief_lines(book: Ledger, prices: dict, hours: float = 6) -> list[str]:
    """Short update in the same style as the stock bot's end-of-day post."""
    from datetime import timedelta, timezone
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=hours)
    total, start = book.equity(prices), ACCOUNT_START * NUM_ACCOUNTS
    cash = sum(a.cash for a in book.accounts.values())
    closed = book.closed
    recent = [t for t in closed if t.closed_at >= cutoff]
    buys = sum(1 for t in closed if t.opened_at and t.opened_at >= cutoff) + \
        sum(1 for h in book.holdings.values() if h.opened_at and h.opened_at >= cutoff)
    lines = [f"Pool: ${total:,.2f} ({total - start:+,.2f} since the ${start:,.0f} start) | cash ${cash:,.2f}",
             f"Last {hours:.0f} hours: {buys} buy(s), {len(recent)} sell(s), realized P&L "
             f"${sum(t.pnl for t in recent):+,.2f}"]
    if recent:
        b, w = max(recent, key=lambda t: t.pnl_pct), min(recent, key=lambda t: t.pnl_pct)
        lines.append(f"Best: {b.account} {b.symbol} {b.pnl_pct:+.1%} | worst: {w.account} {w.symbol} {w.pnl_pct:+.1%}")
    if closed:
        wins = sum(t.pnl > 0 for t in closed)
        lines.append(f"All time: {len(closed)} finished plays, {wins / len(closed):.0%} winners, "
                     f"P&L ${sum(t.pnl for t in closed):+,.2f}")
    rows = account_rows(book, prices)
    up = sum(r["Gain/Loss $"] > 0.005 for r in rows)
    down = sum(r["Gain/Loss $"] < -0.005 for r in rows)
    best, worst = max(rows, key=lambda r: r["Balance"]), min(rows, key=lambda r: r["Balance"])
    lines.append(f"$100 accounts: {up} up, {down} down, {len(rows) - up - down} even | "
                 f"best {best['Account']} ${best['Balance']:.2f} ({best['Rule']}) | "
                 f"worst {worst['Account']} ${worst['Balance']:.2f} ({worst['Rule']})")
    ranking = strategies.ranked(book, STRATEGY_START)
    if ranking:
        avg, wr, n, st = ranking[0]
        lines.append(f"Leading: {st.account} {st.name} - {n} plays, {wr:.0%} wins, {avg:+.2%} avg"
                     + (f" | trailing: {ranking[-1][3].account} {ranking[-1][3].name} {ranking[-1][0]:+.2%} avg"
                        if len(ranking) > 1 else ""))
    learn = learning_lines()
    lines += ["Signals: " + " / ".join(m.lstrip("- ") for m in learn[:2]),
              "Stop width test: " + " / ".join(m.lstrip("- ") for m in learn[2:6])]
    if book.holdings:
        lines += ["", "Holding now:"]
        for acct_id, h in sorted(book.holdings.items()):
            px = prices.get(h.symbol, h.avg_price)
            lines.append(f"{acct_id} {h.symbol} ({strategies.for_account(acct_id).name}): "
                         f"${h.cost:.2f} in, {h.value(px) / h.cost - 1:+.1%}")
    lines += ["", "Full table: trading-data branch → crypto/accounts.csv · every play: crypto/trades.csv"]
    return lines


def summary_lines(book: Ledger, prices: dict) -> list[str]:
    total = book.equity(prices)
    start = ACCOUNT_START * NUM_ACCOUNTS
    rows = strategy_rows(book, prices)
    lines = [f"All {NUM_ACCOUNTS} crypto accounts: **${total:,.2f}** ({total - start:+,.2f}, "
             f"{total / start - 1:+.2%}) | {sum(len(a.trades) for a in book.accounts.values())} plays finished",
             "", "| Account | Rule | Balance | Gain | Plays | Wins | Now |", "|---|---|---|---|---|---|---|"]
    for r in account_rows(book, prices):
        lines.append(f"| {r['Account']} | {r['Rule']} | ${r['Balance']:.2f} | {r['Gain/Loss %']} | "
                     f"{r['Trades done']} | {r['Wins']} | {r['Status']} |")
    recent = book.closed[-10:]
    if recent:
        lines += ["", "**Latest plays:**"]
        for t in reversed(recent):
            lines.append(f"- {t.account} {t.symbol}: {t.pnl_pct:+.2%} (${t.pnl:+.2f}), "
                         f"sold {_t(t.closed_at)[11:]} ET" + (" by its take profit" if t.auto_exit else ""))
    ranking = strategies.ranked(book, STRATEGY_START)
    lines += ["", "**Best accounts so far** (3+ plays):"]
    lines += [f"- {st.account} {st.name}: {avg:+.2%} avg, {n} plays, {wins:.0%} wins"
              for avg, wins, n, st in ranking[:5]] or ["- none yet"]
    lines += ["", "**Followers now:**"]
    for st in strategies.STRATEGIES:
        if st.rule == "follow":
            lines.append(f"- {st.account} {st.name}: {strategies.copy_target(st, ranking)[1]}")
    lines += ["", "**What's working** (plays since " + STRATEGY_START + "):"] + learning_lines()
    lines.append("Every play with why it bought and sold: trades.csv in the crypto folder of the trading-data branch.")
    return lines


def write(book: Ledger, prices: dict, out_dir: str):
    os.makedirs(out_dir, exist_ok=True)

    rows = strategy_rows(book, prices)
    cols = [c for c in rows[0] if not c.startswith("_")]
    _csv(os.path.join(out_dir, "strategies.csv"), [{c: r[c] for c in cols} for r in rows], cols)

    accts = account_rows(book, prices)
    _csv(os.path.join(out_dir, "accounts.csv"), accts)

    why = {}
    for r in journal.closed_trades():
        why.setdefault((r["account"], r["symbol"]), []).append(r)
    trades = []
    for t in reversed(book.closed):
        cands = why.get((t.account, t.symbol), [])
        j = min(cands, key=lambda r: abs((datetime.fromisoformat(r["exit_time"]) - t.closed_at).total_seconds()),
                default={})
        trades.append({
            "Account": t.account, "Strategy": strategies.for_account(t.account).name, "Coin": t.symbol,
            "Bought": _t(t.opened_at), "$ in": round(t.cost, 2), "Sold": _t(t.closed_at),
            "$ out": round(t.proceeds, 2), "Gain/Loss $": round(t.pnl, 2), "Gain/Loss %": _pct(t.pnl_pct),
            "Held (hours)": round((t.closed_at - t.opened_at).total_seconds() / 3600, 1) if t.opened_at else "",
            "Account balance after": round(t.balance_after, 2),
            "Why bought": j.get("entry_reason", ""), "Why sold": j.get("exit_reason", ""),
        })
    _csv(os.path.join(out_dir, "trades.csv"), trades, [
        "Account", "Strategy", "Coin", "Bought", "$ in", "Sold", "$ out", "Gain/Loss $", "Gain/Loss %",
        "Held (hours)", "Account balance after", "Why bought", "Why sold"])

    opens = []
    for acct_id, h in sorted(book.holdings.items()):
        px = prices.get(h.symbol, h.avg_price)
        opens.append({
            "Account": acct_id, "Strategy": strategies.for_account(acct_id).name, "Coin": h.symbol,
            "Bought": _t(h.opened_at), "$ in": round(h.cost, 2), "Value now (after fee)": round(h.value(px), 2),
            "Change": _pct(h.value(px) / h.cost - 1), "Why bought": journal.open_entry(acct_id, h.symbol).get("entry_reason", ""),
        })
    _csv(os.path.join(out_dir, "open_trades.csv"), opens, [
        "Account", "Strategy", "Coin", "Bought", "$ in", "Value now (after fee)", "Change", "Why bought"])

    with open(os.path.join(out_dir, "README.md"), "w", encoding="utf-8") as f:
        f.write(f"# Crypto $100 accounts - updated {datetime.now(ET):%a %b %d, %I:%M %p ET}\n\n"
                + "\n".join(summary_lines(book, prices)) + "\n\n"
                "- [strategies.csv](strategies.csv): **which scalping rule earns the most per trade?** "
                f"(needs {MIN_TRADES}+ trades and a profit after fees)\n"
                "- [accounts.csv](accounts.csv) · [trades.csv](trades.csv) · [open_trades.csv](open_trades.csv)\n\n"
                f"All numbers include a {FEE:.2%} fee per buy and per sell.\n")


def _csv(path: str, rows: list[dict], cols: list[str] | None = None):
    cols = cols or (list(rows[0]) if rows else [])
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
