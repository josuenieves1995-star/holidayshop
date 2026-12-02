"""
Crypto trade journal: a GitHub issue comment for every buy and sell (with the reason),
a daily recap that @-mentions the owner, and state/journal.csv of finished trades.
"""
import csv
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from config import STATE_DIR, FEE

ET = ZoneInfo("America/New_York")
OPEN_PATH = os.path.join(STATE_DIR, "open_trades.json")
JOURNAL_PATH = os.path.join(STATE_DIR, "journal.csv")
META_PATH = os.path.join(STATE_DIR, "journal_meta.json")
ISSUE_TITLE = "Crypto trade journal ($100 paper bot)"
COLUMNS = ["account", "strategy", "symbol", "entry_time", "entry_price", "dollars", "entry_reason",
           "exit_time", "exit_price", "exit_reason", "pnl", "pnl_pct", "hold_hours", "account_balance_after"]


def now_et() -> datetime:
    return datetime.now(ET)


def _fmt(dt: datetime) -> str:
    return dt.astimezone(ET).strftime("%a %b %d, %I:%M %p ET")


def _load(path: str, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(path: str, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)


def _github(method: str, path: str, body: dict | None = None):
    token, repo = os.getenv("GITHUB_TOKEN"), os.getenv("GITHUB_REPOSITORY")
    if not token or not repo:
        return None
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}{path}",
        data=json.dumps(body).encode() if body is not None else None, method=method,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read() or b"null")


STOCK_ISSUE_TITLE = "Trade journal ($100 paper bot)"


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


TRADE_BODY = ("Every buy and sell the crypto paper-trading bot makes, with the reason.\n\n"
              "Tap **Subscribe** to get a phone notification for each trade.")
STOCK_BODY = ("Every buy and sell the paper-trading bots make, with the reason, plus daily recaps.\n\n"
              "Tap **Subscribe** to get a phone notification for each trade.")


def ensure_issue(title: str = ISSUE_TITLE, key: str = "issue", body: str | None = None) -> int | None:
    meta = _load(META_PATH, {})
    if meta.get(key):
        return meta[key]
    number, _ = _latest_issue(title)
    if number is None:
        created = _github("POST", "/issues", {"title": title, "body": body or TRADE_BODY})
        number = created["number"] if created else None
    if number:
        meta[key] = number
        _save(META_PATH, meta)
    return number


def _remember(key: str):
    def save(number):
        meta = _load(META_PATH, {})
        meta[key] = number
        _save(META_PATH, meta)
    return save


def post(text: str, summary_issue: bool = False):
    print(text, flush=True)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text + "\n\n")
    if not summary_issue:
        # One place for updates (Dec 2): crypto buys and sells are no longer posted one by one
        # (hundreds a day with 72 accounts); every play is in trades.csv on the trading-data
        # branch, and the 6-hourly summaries go to the single trade journal issue.
        return
    try:
        title, key, body = STOCK_ISSUE_TITLE, "stock_issue", STOCK_BODY
        n = ensure_issue(title, key, body)
        if n:
            _comment(title, n, text, body, _remember(key))
    except Exception as e:
        print(f"(journal post failed: {e})")


def record_entry(account: str, strategy: str, symbol: str, dollars: float, price: float,
                 reason: str, stop: float, target: float, hold_hours: int, balance: float,
                 guard: str = "tp"):
    t = now_et()
    trades = _load(OPEN_PATH, {})
    trades[account] = {"symbol": symbol, "strategy": strategy, "entry_time": t.isoformat(),
                       "entry_price": price, "dollars": dollars, "entry_reason": reason}
    _save(OPEN_PATH, trades)
    if guard == "stop":
        plan = (f"stop loss -{stop:.1%} after fees (order waits at Alpaca), "
                f"take profit +{target:.1%} after fees (checked every 30 seconds), safety limit {hold_hours:.0f}h")
    else:
        plan = (f"take profit +{target:.1%} after fees (order waits at Alpaca), "
                f"stop loss -{stop:.1%} after fees (checked every 30 seconds), safety limit {hold_hours:.0f}h")
    post(f"🟢 **BUY {symbol}** - account **{account}** [{strategy}] (${balance:.2f}) puts ${dollars:.2f} in "
         f"@ ~${price:,.6g}\n🕒 {_fmt(t)}\n**Why:** {reason}\n**Plan:** {plan}")


def record_exit(account: str, strategy: str, symbol: str, cost: float, proceeds: float, price: float,
                reason: str, opened_at: datetime | None, balance_after: float,
                when: datetime | None = None):
    t = when.astimezone(now_et().tzinfo) if when else now_et()
    trades = _load(OPEN_PATH, {})
    entry = trades.pop(account, {}) if trades.get(account, {}).get("symbol") == symbol else {}
    _save(OPEN_PATH, trades)
    start = datetime.fromisoformat(entry["entry_time"]) if entry.get("entry_time") else opened_at
    hours = (t - start).total_seconds() / 3600 if start else 0.0
    pnl = proceeds - cost
    pnl_pct = pnl / cost if cost else 0.0
    row = {
        "account": account, "strategy": strategy, "symbol": symbol,
        "entry_time": start.isoformat() if start else "", "entry_price": entry.get("entry_price", ""),
        "dollars": round(cost, 2), "entry_reason": entry.get("entry_reason", ""),
        "exit_time": t.isoformat(), "exit_price": price, "exit_reason": reason,
        "pnl": round(pnl, 4), "pnl_pct": round(pnl_pct, 4), "hold_hours": round(hours, 1),
        "account_balance_after": round(balance_after, 2),
    }
    new = not os.path.exists(JOURNAL_PATH)
    with open(JOURNAL_PATH, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        if new:
            w.writeheader()
        w.writerow(row)
    icon = "✅" if pnl >= 0 else "🔻"
    post(f"{icon} **SELL {symbol}** - account **{account}** [{strategy}] {pnl_pct:+.1%} (${pnl:+.2f}, after fees)\n"
         f"🕒 {_fmt(t)} - held {hours:.1f}h\n**Why:** {reason}\n"
         f"**Bought because:** {row['entry_reason'] or '-'}\n**Account {account} now:** ${balance_after:.2f}")


def closed_trades() -> list[dict]:
    try:
        with open(JOURNAL_PATH, encoding="utf-8") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def open_entry(account: str, symbol: str) -> dict:
    e = _load(OPEN_PATH, {}).get(account, {})
    return e if e.get("symbol") == symbol else {}


SLOTS = {1: "night", 7: "morning", 13: "afternoon", 19: "evening"}  # summary hours, ET


def daily_recap(lines: list[str]):
    """A summary every 6 hours (crypto trades 24/7): from 1 AM, 7 AM, 1 PM and 7 PM ET.
    Each @-mentions the owner so GitHub emails it; a Claude task also pushes it to the phone."""
    meta = _load(META_PATH, {})
    now = now_et()
    start = max(h for h in SLOTS if h <= now.hour) if now.hour >= 1 else 19
    day = now.date() if now.hour >= 1 else now.date() - timedelta(days=1)
    key = f"{day.isoformat()}-{start:02d}"
    if meta.get("brief_slot") == key:
        return
    user = os.getenv("NOTIFY_USER", "").strip()
    mention = f"@{user} " if user else ""
    post(f"📊 Crypto {SLOTS[start]} update {mention}- {now:%a %b %d, %I:%M %p} ET\n" + "\n".join(lines),
         summary_issue=True)
    meta["brief_slot"] = key
    _save(META_PATH, meta)


def record_auto_exits(book):
    """Log trades that Alpaca's own exit orders (take profit or stop) sold since the last run."""
    import strategies
    for acct_id, e in list(_load(OPEN_PATH, {}).items()):
        acct = book.accounts.get(acct_id)
        if acct is None or acct.symbol == e.get("symbol"):
            continue
        start = datetime.fromisoformat(e["entry_time"]) if e.get("entry_time") else None
        t = next((t for t in reversed(acct.trades) if t.symbol == e.get("symbol") and t.auto_exit
                  and (start is None or t.closed_at >= start - timedelta(minutes=10))), None)
        if t is None:
            continue
        st = strategies.by_key(t.key or "") or strategies.for_account(acct_id)
        if t.auto_exit == "stop":
            why = (f"stop loss hit ({t.pnl_pct:+.2%} after fees, limit -{st.stop:.1%}) - "
                   f"sold by Alpaca's stop order the moment the price got there")
        else:
            why = (f"take profit hit ({t.pnl_pct:+.2%} after fees, target +{st.target:.1%}) - "
                   f"sold by Alpaca's order the moment the price got there")
        try:
            record_exit(acct_id, st.name, t.symbol, t.cost, t.proceeds,
                        t.proceeds / t.qty / (1 - FEE), why, t.opened_at, t.balance_after, when=t.closed_at)
        except Exception as err:
            print(f"Could not log Alpaca exit for {t.symbol} ({acct_id}): {err}")


def forget_reset_entries():
    """Drop open-trade notes from before an account was restarted at $100."""
    from config import ACCOUNT_RESETS
    trades = _load(OPEN_PATH, {})
    changed = False
    for acct, reset in ACCOUNT_RESETS.items():
        e = trades.get(acct)
        if e and (e.get("entry_time") or "") and \
                datetime.fromisoformat(e["entry_time"]) < datetime.fromisoformat(reset.replace("Z", "+00:00")):
            trades.pop(acct)
            changed = True
    if changed:
        _save(OPEN_PATH, trades)
