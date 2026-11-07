"""
Crypto trade journal: a GitHub issue comment for every buy and sell (with the reason),
a daily recap that @-mentions the owner, and state/journal.csv of finished trades.
"""
import csv
import json
import os
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

from config import STATE_DIR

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


def ensure_issue() -> int | None:
    meta = _load(META_PATH, {})
    if meta.get("issue"):
        return meta["issue"]
    for page in range(1, 6):
        issues = _github("GET", f"/issues?state=all&per_page=100&page={page}") or []
        for i in issues:
            if i.get("title") == ISSUE_TITLE and "pull_request" not in i:
                meta["issue"] = i["number"]
                _save(META_PATH, meta)
                return i["number"]
        if len(issues) < 100:
            break
    created = _github("POST", "/issues", {
        "title": ISSUE_TITLE,
        "body": ("Every buy and sell the crypto paper-trading bot makes, with the reason, plus a daily recap.\n\n"
                 "Tap **Subscribe** to get a phone notification for each trade."),
    })
    if created:
        meta["issue"] = created["number"]
        _save(META_PATH, meta)
        return created["number"]
    return None


def post(text: str):
    print(text, flush=True)
    summary = os.getenv("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text + "\n\n")
    try:
        n = ensure_issue()
        if n:
            _github("POST", f"/issues/{n}/comments", {"body": text})
    except Exception as e:
        print(f"(journal post failed: {e})")


def record_entry(account: str, strategy: str, symbol: str, dollars: float, price: float,
                 reason: str, stop: float, target: float, hold_hours: int, balance: float):
    t = now_et()
    trades = _load(OPEN_PATH, {})
    trades[account] = {"symbol": symbol, "strategy": strategy, "entry_time": t.isoformat(),
                       "entry_price": price, "dollars": dollars, "entry_reason": reason}
    _save(OPEN_PATH, trades)
    plan = ("hold (benchmark, never sells)" if hold_hours == 0 else
            f"sell at ${price * (1 - stop):,.6g} (stop) or ${price * (1 + target):,.6g} (target), "
            f"or after {hold_hours}h")
    post(f"🟢 **BUY {symbol}** - account **{account}** [{strategy}] (${balance:.2f}) puts ${dollars:.2f} in "
         f"@ ~${price:,.6g}\n🕒 {_fmt(t)}\n**Why:** {reason}\n**Plan:** {plan}")


def record_exit(account: str, strategy: str, symbol: str, cost: float, proceeds: float, price: float,
                reason: str, opened_at: datetime | None, balance_after: float):
    t = now_et()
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


def daily_recap(lines: list[str]):
    """Twice a day (crypto trades 24/7): a morning summary from 7 AM ET and an evening
    one from 8 PM ET. Each @-mentions the owner so GitHub emails and pushes it."""
    meta = _load(META_PATH, {})
    now = now_et()
    today = now.date().isoformat()
    if 7 <= now.hour < 12 and meta.get("morning_date") != today:
        key, title = "morning_date", "Crypto morning summary"
    elif now.hour >= 20 and meta.get("recap_date") != today:
        key, title = "recap_date", "Crypto evening recap"
    else:
        return
    user = os.getenv("NOTIFY_USER", "").strip()
    mention = f"@{user} " if user else ""
    post(f"📊 **{title} {mention}- {now:%a %b %d}**\n" + "\n".join(lines))
    meta[key] = today
    _save(META_PATH, meta)
