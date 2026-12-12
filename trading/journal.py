"""
Trade journal: why each trade was entered and exited, and what the bots learn from it.

- state/open_trades.json : entry details for trades still open
- state/journal.csv      : one row per finished trade (entry + exit), used for learning
- GitHub issue "Trade journal": a comment per buy/sell + a daily recap (phone friendly)
"""
import csv
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from config import STATE_DIR, MIN_SIGNAL_CONFIDENCE, CONFIDENCE_BOUNDS, BUDGET, THRESHOLD_RESET

ET = ZoneInfo("America/New_York")
OPEN_PATH = os.path.join(STATE_DIR, "open_trades.json")
JOURNAL_PATH = os.path.join(STATE_DIR, "journal.csv")
LEARN_PATH = os.path.join(STATE_DIR, "learning.json")
ISSUE_PATH = os.path.join(STATE_DIR, "journal_issue.json")
ISSUE_TITLE = "Trade journal ($100 paper bot)"

COLUMNS = [
    "account", "strategy", "agent", "symbol", "entry_time", "entry_price", "qty", "dollars", "confidence",
    "entry_reason", "exit_time", "exit_price", "exit_reason", "pnl", "pnl_pct",
    "hold_hours", "account_balance_after",
]


def now_et() -> datetime:
    return datetime.now(ET)


def _fmt_time(dt: datetime) -> str:
    return dt.astimezone(ET).strftime("%a %b %d, %I:%M %p ET")


def _load_json(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save_json(path: str, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)


# ---------------------------------------------------------------- GitHub issue
def _github(method: str, path: str, body: dict | None = None):
    token, repo = os.getenv("GITHUB_TOKEN"), os.getenv("GITHUB_REPOSITORY")
    if not token or not repo:
        return None
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}{path}",
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read() or b"null")


ISSUE_COMMENT_LIMIT = 2400   # GitHub allows 2,500 comments per issue


def _latest_issue(title: str) -> tuple:
    """(number, part) of the newest part of a journal issue ("Title", "Title (part 2)", ...)."""
    best = (None, 0)
    for page in range(1, 11):
        issues = _github("GET", f"/issues?state=all&per_page=100&page={page}") or []
        for i in issues:
            t = i.get("title", "")
            if "pull_request" in i:
                continue
            if t == title:
                part = 1
            elif t.startswith(title + " (part ") and t.endswith(")"):
                try:
                    part = int(t[len(title) + 7:-1])
                except ValueError:
                    continue
            else:
                continue
            if part > best[1]:
                best = (i["number"], part)
        if len(issues) < 100:
            break
    return best


def _comment(title: str, number: int, text: str, body: str, remember) -> None:
    """Post a comment. When the issue is full (GitHub stops at 2,500 comments), carry on in the
    next part ("Title (part 2)"), creating it if needed, and remember its number."""
    try:
        _github("POST", f"/issues/{number}/comments", {"body": text})
        return
    except urllib.error.HTTPError as e:
        if e.code not in (403, 422):
            raise
        info = _github("GET", f"/issues/{number}") or {}
        if info.get("comments", 0) < ISSUE_COMMENT_LIMIT:
            raise
    latest, part = _latest_issue(title)
    if latest is None or latest == number:
        user = os.getenv("NOTIFY_USER", "").strip()
        created = _github("POST", "/issues", {
            "title": f"{title} (part {max(part, 1) + 1})",
            "body": body + f"\n\nContinues #{number}, which reached GitHub's limit of 2,500 comments."
                    + (f" @{user}" if user else ""),
        })
        latest = created["number"]
        try:
            _github("PATCH", f"/issues/{number}", {"state": "closed", "state_reason": "completed"})
        except Exception:
            pass
    remember(latest)
    _github("POST", f"/issues/{latest}/comments", {"body": text})


ISSUE_BODY = ("Every buy and sell the paper-trading bots make, with the reason, plus daily recaps.\n\n"
              "Tap **Subscribe** to get a phone notification for each trade.")


def ensure_issue() -> int | None:
    saved = _load_json(ISSUE_PATH, {})
    if saved.get("number"):
        return saved["number"]
    number, _ = _latest_issue(ISSUE_TITLE)
    if number is None:
        created = _github("POST", "/issues", {"title": ISSUE_TITLE, "body": ISSUE_BODY})
        number = created["number"] if created else None
    if number:
        _save_json(ISSUE_PATH, {"number": number})
    return number


def post(text: str):
    """Best effort: never let a GitHub hiccup stop trading."""
    print(text, flush=True)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text + "\n\n")
    try:
        n = ensure_issue()
        if n:
            _comment(ISSUE_TITLE, n, text, ISSUE_BODY, lambda m: _save_json(ISSUE_PATH, {"number": m}))
    except Exception as e:
        print(f"(journal post failed: {e})")


# ---------------------------------------------------------------- entries/exits
def record_entry(agent: str, account: str, symbol: str, dollars: float, price: float, confidence: float,
                 reasons: list[str], stop: float, target: float, max_hold_days: int,
                 account_balance: float, strategy: str = ""):
    t = now_et()
    trades = _load_json(OPEN_PATH, {})
    trades[account] = {
        "account": account, "strategy": strategy, "agent": agent, "symbol": symbol,
        "entry_time": t.isoformat(), "entry_price": price,
        "dollars": dollars, "confidence": confidence, "entry_reason": "; ".join(reasons),
    }
    _save_json(OPEN_PATH, trades)
    if agent == "main":
        learn = _load_json(LEARN_PATH, {})
        learn["last_main_buy"] = t.date().isoformat()
        _save_json(LEARN_PATH, learn)
    hold = "before today's close" if max_hold_days == 0 else f"after {max_hold_days} trading days"
    post(
        f"🟢 **BUY {symbol}** - account **{account}** [{strategy}] (${account_balance:.2f}) puts "
        f"${dollars:.2f} in @ ~${price:.2f} ({agent} bot)\n"
        f"🕒 {_fmt_time(t)}\n"
        f"**Why:** " + "; ".join(reasons) + "\n"
        f"**Plan:** sell at ${stop:.2f} (stop loss) or ${target:.2f} (take profit), or {hold}"
    )


def open_entry(account: str, symbol: str) -> dict:
    """Entry details for an open trade (newer files are keyed by account, older by symbol)."""
    trades = _load_json(OPEN_PATH, {})
    e = trades.get(account)
    if e and e.get("symbol", symbol) == symbol:
        return e
    return trades.get(symbol, {})


def _ensure_journal_columns():
    """Older journals had no account column; rewrite them in the current layout."""
    if not os.path.exists(JOURNAL_PATH):
        return
    with open(JOURNAL_PATH, encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames == COLUMNS:
            return
        rows = list(reader)
    with open(JOURNAL_PATH, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            r.setdefault("account", "")
            r.setdefault("strategy", "")
            r.setdefault("account_balance_after", "")
            w.writerow(r)


def record_exit(agent: str, account: str, symbol: str, qty: float, entry_price: float, exit_price: float,
                reason: str, opened_at: datetime | None, account_balance_after: float, strategy: str = "",
                when: datetime | None = None):
    t = when.astimezone(now_et().tzinfo) if when else now_et()
    trades = _load_json(OPEN_PATH, {})
    entry = trades.get(account) if trades.get(account, {}).get("symbol") == symbol else None
    entry = trades.pop(account) if entry else trades.pop(symbol, {})
    _save_json(OPEN_PATH, trades)

    start = datetime.fromisoformat(entry["entry_time"]) if entry.get("entry_time") else opened_at
    hold_hours = (t - start).total_seconds() / 3600 if start else 0.0
    pnl = (exit_price - entry_price) * qty
    pnl_pct = (exit_price / entry_price - 1) if entry_price else 0.0

    row = {
        "account": account, "strategy": strategy, "agent": agent, "symbol": symbol,
        "entry_time": start.isoformat() if start else "",
        "entry_price": round(entry_price, 4), "qty": round(qty, 6),
        "dollars": round(entry.get("dollars", entry_price * qty), 2),
        "confidence": round(entry.get("confidence", 0.0), 4),
        "entry_reason": entry.get("entry_reason", "(entered before journal existed)"),
        "exit_time": t.isoformat(), "exit_price": round(exit_price, 4), "exit_reason": reason,
        "pnl": round(pnl, 4), "pnl_pct": round(pnl_pct, 4), "hold_hours": round(hold_hours, 1),
        "account_balance_after": round(account_balance_after, 2),
    }
    _ensure_journal_columns()
    new = not os.path.exists(JOURNAL_PATH)
    with open(JOURNAL_PATH, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        if new:
            w.writeheader()
        w.writerow(row)

    icon = "✅" if pnl >= 0 else "🔻"
    held = f"{hold_hours / 24:.1f} days" if hold_hours >= 24 else f"{hold_hours:.1f} hours"
    post(
        f"{icon} **SELL {symbol}** - account **{account}** [{strategy}] {pnl_pct:+.1%} (${pnl:+.2f}) ({agent} bot)\n"
        f"🕒 {_fmt_time(t)} - held {held}\n"
        f"**Why:** {reason}\n"
        f"**Bought because:** {row['entry_reason']}\n"
        f"**Account {account} now:** ${account_balance_after:.2f} (started at $100)"
    )
    if agent == "main":
        adapt_threshold()


def closed_trades(agent: str | None = None) -> list[dict]:
    try:
        with open(JOURNAL_PATH, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    except OSError:
        return []
    return [r for r in rows if agent is None or r["agent"] == agent]


# ---------------------------------------------------------------- learning
def threshold() -> float:
    return _load_json(LEARN_PATH, {}).get("main_threshold", MIN_SIGNAL_CONFIDENCE)


def adapt_threshold(window: int = 20, min_trades: int = 8):
    """Learn from results: be pickier after losing streaks, looser after winning ones.
    At most one step per trading day (Dec 12: it ran after every sell, so one bad session of
    13 stop-losses pushed the bar 55% -> 68% in a day and stopped all buying)."""
    recent = closed_trades("main")[-window:]
    if len(recent) < min_trades:
        return
    learn = _load_json(LEARN_PATH, {})
    today = now_et().date().isoformat()
    if learn.get("last_adapt") == today:
        return
    win_rate = sum(float(r["pnl"]) > 0 for r in recent) / len(recent)
    old = learn.get("main_threshold", MIN_SIGNAL_CONFIDENCE)
    lo, hi = CONFIDENCE_BOUNDS
    if win_rate < 0.45:
        new = min(hi, old + 0.02)
    elif win_rate > 0.60:
        new = max(lo, old - 0.01)
    else:
        return
    if abs(new - old) < 1e-9:
        return
    new = round(new, 2)
    learn["main_threshold"], learn["last_adapt"] = new, today
    _save_json(LEARN_PATH, learn)
    direction = "pickier" if new > old else "less picky"
    post(f"🧠 **Learning:** last {len(recent)} stock trades won {win_rate:.0%}, so the main bot is "
         f"getting {direction}: buy bar {old:.0%} → {new:.0%}.")


def unstick_threshold(step: float = 0.03):
    """Morning prep: if the main bot bought nothing on the last trading day, lower its buy bar.
    The bar only moves after finished trades, so without this a high bar (no buys, so no new
    results) would stay stuck and every stock account would sit idle."""
    learn = _load_json(LEARN_PATH, {})
    if THRESHOLD_RESET and learn.get("threshold_reset") != THRESHOLD_RESET[0]:
        old = learn.get("main_threshold", MIN_SIGNAL_CONFIDENCE)
        learn["main_threshold"], learn["threshold_reset"] = THRESHOLD_RESET[1], THRESHOLD_RESET[0]
        _save_json(LEARN_PATH, learn)
        post(f"🧠 **Owner reset:** the stock bot's buy bar goes from {old:.0%} to {THRESHOLD_RESET[1]:.0%} "
             f"({THRESHOLD_RESET[2]}). It keeps adjusting from its results after this.")
        return
    last = learn.get("last_main_buy")
    if not last:
        times = [r["entry_time"][:10] for r in closed_trades("main") if r.get("entry_time")]
        last = max(times) if times else None
    prev = now_et().date() - timedelta(days=1)
    while prev.weekday() >= 5:
        prev -= timedelta(days=1)
    if last and last >= prev.isoformat():
        return
    old = learn.get("main_threshold", MIN_SIGNAL_CONFIDENCE)
    new = round(max(CONFIDENCE_BOUNDS[0], old - step), 2)
    if new >= old:
        return
    learn["main_threshold"] = new
    _save_json(LEARN_PATH, learn)
    post(f"🧠 **Learning:** the stock bot bought nothing on {prev:%a %b %d} (last buy {last or 'never'}), "
         f"so its buy bar loosens: {old:.0%} → {new:.0%}. Strategy groups still apply their own filters.")


# ---------------------------------------------------------------- updates for the owner
def _mention() -> str:
    """@-mentioning the owner makes GitHub send them an email + phone notification."""
    user = os.getenv("NOTIFY_USER", "").strip()
    return f"@{user} " if user else ""


def _all_time_line(rows: list[dict]) -> str:
    if not rows:
        return "All time: no finished trades yet"
    wins = sum(float(r["pnl"]) > 0 for r in rows)
    return (f"All time: {len(rows)} finished trades, {wins / len(rows):.0%} winners, "
            f"P&L ${sum(float(r['pnl']) for r in rows):+.2f}")


def _positions_lines(positions: list[tuple]) -> list[str]:
    """positions: (account, agent, symbol, cost, change_pct)"""
    if not positions:
        return ["No open trades."]
    return [f"- {acct} {sym} ({agent}): ${cost:.2f} in, {chg:+.1%}" for acct, agent, sym, cost, chg in positions]


def morning_briefing(equity: float, cash: float, positions: list[tuple], accounts_line: str,
                     penny_watchlist: list[str], model_note: str):
    learn = _load_json(LEARN_PATH, {})
    today = now_et().date().isoformat()
    if learn.get("briefing_date") == today:
        return
    rows = closed_trades()
    lines = [
        f"🌅 **Good morning {_mention()}- {now_et():%a %b %d}.** The bots are ready for the 9:30 AM ET open.",
        f"Pool: **${equity:,.2f}** ({equity - BUDGET:+,.2f} since the ${BUDGET:,.0f} start) | cash ${cash:,.2f}",
        _all_time_line(rows),
        accounts_line,
        "",
        "**Open trades:**", *_positions_lines(positions),
        "",
        f"**Today's plan:** stock bot buys when its odds are ≥ {threshold():.0%}. {model_note}",
        f"Penny stocks on watch: {', '.join(penny_watchlist[:8]) or 'none found'}"
        + (f" (+{len(penny_watchlist) - 8} more)" if len(penny_watchlist) > 8 else ""),
    ]
    post("\n".join(lines))
    learn["briefing_date"] = today
    _save_json(LEARN_PATH, learn)


def daily_recap(equity: float, cash: float, positions: list[tuple], accounts_line: str):
    learn = _load_json(LEARN_PATH, {})
    today = now_et().date().isoformat()
    if learn.get("recap_date") == today:
        return
    rows = closed_trades()
    today_rows = [r for r in rows if r["exit_time"][:10] == today]
    buys_today = sum(1 for t in _load_json(OPEN_PATH, {}).values() if t["entry_time"][:10] == today)
    best = max(today_rows, key=lambda r: float(r["pnl"]), default=None)
    worst = min(today_rows, key=lambda r: float(r["pnl"]), default=None)
    lines = [
        f"📊 **End of day {_mention()}- {now_et():%a %b %d}**",
        f"Pool: **${equity:,.2f}** ({equity - BUDGET:+,.2f} since the ${BUDGET:,.0f} start) | cash ${cash:,.2f}",
        f"Today: {buys_today} buy(s), {len(today_rows)} sell(s), "
        f"realized P&L ${sum(float(r['pnl']) for r in today_rows):+.2f}",
    ]
    if best is not None and best is not worst:
        lines.append(f"Best: {best['symbol']} {float(best['pnl_pct']):+.1%} | worst: {worst['symbol']} {float(worst['pnl_pct']):+.1%}")
    elif best is not None:
        lines.append(f"Trade: {best['symbol']} {float(best['pnl_pct']):+.1%}")
    lines += [
        _all_time_line(rows),
        accounts_line,
        "", "**Holding overnight:**", *_positions_lines(positions),
        "",
        f"Stock bot buy bar: {threshold():.0%} | full table: `trading-data` branch → accounts.csv",
    ]
    post("\n".join(lines))
    learn["recap_date"] = today
    _save_json(LEARN_PATH, learn)


def record_auto_exits(book, agent: str, on_exit=None):
    """Log trades that Alpaca's own stop/target orders sold since the last run, the same
    way the bot logs its own sales. on_exit(trade, change) lets the bot learn from them."""
    import strategies
    for acct_id, e in list(_load_json(OPEN_PATH, {}).items()):
        acct = book.accounts.get(acct_id)
        if e.get("agent") != agent or acct is None or acct.symbol == e.get("symbol"):
            continue
        start = datetime.fromisoformat(e["entry_time"]) if e.get("entry_time") else None
        t = next((t for t in reversed(acct.trades) if t.symbol == e.get("symbol") and t.auto_exit
                  and (start is None or t.closed_at >= start - timedelta(minutes=10))), None)
        if t is None:
            continue
        strat = strategies.for_account(acct_id)
        buy, sell = t.cost / t.qty, t.proceeds / t.qty
        change = sell / buy - 1
        ex = strat.exits.get(agent)
        if t.auto_exit == "stop":
            reason = f"stop loss hit ({change:+.1%}, limit -{ex.stop:.1%}) - sold by Alpaca within seconds" if ex \
                else f"stop loss hit ({change:+.1%}) - sold by Alpaca"
        else:
            reason = f"take profit hit ({change:+.1%}, target +{ex.target:.1%}) - sold by Alpaca within seconds" if ex \
                else f"take profit hit ({change:+.1%}) - sold by Alpaca"
        try:
            record_exit(agent, acct_id, t.symbol, t.qty, buy, sell, reason, t.opened_at,
                        t.balance_after, strat.name, when=t.closed_at)
            if on_exit:
                on_exit(t, change)
        except Exception as err:
            print(f"Could not log Alpaca exit for {t.symbol} ({acct_id}): {err}")
