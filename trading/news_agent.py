"""
News agent (from Dec 15): trades stocks on fresh news headlines, in accounts A61-A84.

Every cycle (about once a minute while the market is open) it reads the last hour of Alpaca's
news feed, classifies each headline (news.py), and offers each fresh story to six groups of
four $100 accounts, each testing a different kind of news:

  N1 A61-A64  any good headline about 1-3 stocks
  N2 A65-A68  earnings beat / raised guidance
  N3 A69-A72  analyst upgrade / price target raised
  N4 A73-A76  deal or approval (buyout target, big contract, FDA approval)
  N5 A77-A80  strong good news (2+ signals) that the price confirms (up 1%-8% today)
  N6 A81-A84  bounce: bad news that knocked the stock down 5%+ today

From Dec 21, four groups of three accounts test the rules the 120-day news replay
(analysis/news_study2.py) supported, in both the older and newer part of the data:

  N7  A85-A87  crash bounce: bad news, stock down 5%+ today ($5+), -5%/+10%, up to 5 days
  N8  A88-A90  crash bounce: any news, stock down 5%+ today ($5+), -8% stop, no target, 3 days
  N9  A91-A93  overnight news (after the close / before the open), stock opened 8%+ higher:
               buy at 10:00, -8% stop, sell before the close
  N10 A94-A96  overnight good news, stock opened 3-15% higher: buy at 10:00, -3%/+6%, same day

From Dec 30, the bounce groups (N6 A81-A84, N7 A85-A87, N8 A88-A90: 18 live trades, 17% wins,
-$47) were replaced by variants of the rules that wait for the price to confirm good news:

  N11 A81-A84  strong good news (2+ signals), stock up 1%-8% today: -3%/+6%, up to 3 days
  N12 A85-A87  analyst upgrade, stock up 1%-8% today: -2%/+4%, up to 3 days
  N13 A88-A90  overnight good news, stock opened 3-15% higher: buy at 10:00, -3%/+6%, up to 2 days

Freshness matters: N1-N5, N7 and N8 only act on stories under 15 minutes old (N6 under 60), so
a trade isn't late to the news. Overnight groups act once, between 10:00 and 10:30.
Each story is used once per group. Long only, like the other bots.
"""
import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import broker
import journal
import ledger as ledger_mod
import news
import risk
import strategies
from config import ALPACA_API_KEY, ALPACA_SECRET_KEY, STATE_DIR, NO_NEW_ENTRIES_BEFORE_CLOSE_MIN
from logger import log_event

AGENT = "news"
SEEN_PATH = os.path.join(STATE_DIR, "news_seen.json")
OVERNIGHT_PATH = os.path.join(STATE_DIR, "news_overnight_done.txt")
ET = ZoneInfo("America/New_York")
OVERNIGHT_WINDOW = (10 * 60, 10 * 60 + 30)   # overnight groups buy between 10:00 and 10:30 ET
MIN_PRICE = 3.0        # no penny stocks (the penny bot lost under every setting)
MAX_TODAY = 0.10       # don't chase a stock already up 10%+ today


@dataclass(frozen=True)
class NewsRule:
    kinds: tuple = ()            # event types that count (empty = any good news)
    min_score: int = 1           # positive signals minus negative ones
    today_min: float | None = None
    today_max: float | None = MAX_TODAY
    bad_news: bool = False       # True = buy the bounce after bad news instead
    max_age_min: float = 15
    any_news: bool = False       # True = any story with a clear event, good or bad
    overnight: bool = False      # True = stories from after the last close / before the open
    gap_min: float | None = None # how far the stock opened above (+) / below (-) the last close
    gap_max: float | None = None
    min_price: float = 3.0

    def matches(self, a: news.Article, snap: dict) -> bool:
        r = a.read
        if self.any_news:
            ok = bool(r.kinds or r.bad)
        elif self.bad_news:
            ok = bool(r.bad) and r.score < 0
        else:
            ok = r.good and r.score >= self.min_score and (not self.kinds or r.kinds & set(self.kinds))
        if not ok:
            return False
        if self.overnight:
            if not (is_overnight(a.created) and in_overnight_window()):
                return False
        elif a.age_min() > self.max_age_min:
            return False
        today, gap = snap.get("today"), snap.get("gap")
        if self.today_min is not None and (today is None or today < self.today_min):
            return False
        if self.today_max is not None and (today is None or today > self.today_max):
            return False
        if self.gap_min is not None and (gap is None or gap < self.gap_min):
            return False
        if self.gap_max is not None and (gap is None or gap > self.gap_max):
            return False
        return True

    def describe(self) -> str:
        if self.any_news:
            what = "any news"
        elif self.bad_news:
            what = "bad news"
        else:
            what = ("news: " + " / ".join(self.kinds)) if self.kinds else "any good news"
            if self.min_score > 1:
                what += f" with {self.min_score}+ good signals"
        if self.overnight:
            parts = [f"{what} from after the last close / before the open, bought 10:00-10:30"]
        else:
            parts = [f"{what} under {self.max_age_min:.0f} min old"]
        if self.gap_min is not None:
            parts.append(f"stock opened {self.gap_min:+.0%} or more")
        if self.gap_max is not None:
            parts.append(f"opened at most {self.gap_max:+.0%}")
        if self.min_price > 3:
            parts.append(f"price ${self.min_price:.0f}+")
        if self.today_min is not None:
            parts.append(f"stock {self.today_min:+.0%} or more today")
        if self.today_max is not None:
            parts.append(f"stock at most {self.today_max:+.0%} today")
        return ", ".join(parts)


RULES = {
    "N1": NewsRule(),
    "N2": NewsRule(kinds=("earnings",)),
    "N3": NewsRule(kinds=("analyst",)),
    "N4": NewsRule(kinds=("deal", "approval")),
    "N5": NewsRule(min_score=2, today_min=0.01, today_max=0.08),
    "N11": NewsRule(min_score=2, today_min=0.01, today_max=0.08),
    "N12": NewsRule(kinds=("analyst",), today_min=0.01, today_max=0.08),
    "N13": NewsRule(overnight=True, today_max=None, gap_min=0.03, gap_max=0.15),
    "N9": NewsRule(any_news=True, overnight=True, today_max=None, gap_min=0.08),
    "N10": NewsRule(overnight=True, today_max=None, gap_min=0.03, gap_max=0.15),
}


def _last_close(now: datetime) -> datetime:
    """4 PM ET on the previous weekday (holidays aside)."""
    d = now.astimezone(ET).date() - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return datetime(d.year, d.month, d.day, 16, 0, tzinfo=ET)


def is_overnight(t: datetime, now: datetime | None = None) -> bool:
    """Published after the last close and before this morning's open."""
    now = (now or datetime.now(ET)).astimezone(ET)
    opening = now.replace(hour=9, minute=30, second=0, microsecond=0)
    return _last_close(now) <= t.astimezone(ET) < opening


def in_overnight_window(now: datetime | None = None) -> bool:
    now = (now or datetime.now(ET)).astimezone(ET)
    return OVERNIGHT_WINDOW[0] <= now.hour * 60 + now.minute < OVERNIGHT_WINDOW[1]


def _overnight_stories() -> list:
    """Once a day, in the 10:00-10:30 window: every story since the last close."""
    if not in_overnight_window():
        return []
    today = datetime.now(ET).date().isoformat()
    try:
        with open(OVERNIGHT_PATH, encoding="utf-8") as f:
            if f.read().strip() == today:
                return []
    except OSError:
        pass
    now = datetime.now(ET)
    minutes = int((now - _last_close(now)).total_seconds() / 60) + 5
    arts = news.fetch(ALPACA_API_KEY, ALPACA_SECRET_KEY, minutes=minutes)
    with open(OVERNIGHT_PATH, "w", encoding="utf-8") as f:
        f.write(today)
    out = [a for a in arts if is_overnight(a.created)]
    log_event(f"[News] Overnight scan: {len(out)} stories since the last close")
    return out


def _load_seen() -> dict:
    try:
        with open(SEEN_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_seen(seen: dict):
    # keep the last ~2,000 entries so the file stays small
    items = sorted(seen.items(), key=lambda kv: kv[1])[-2000:]
    with open(SEEN_PATH, "w", encoding="utf-8") as f:
        json.dump(dict(items), f)


def _stock_symbol(sym: str) -> bool:
    return sym.isalpha() and sym.isupper() and 1 <= len(sym) <= 5


def run_cycle():
    client, raw, data_client = broker.get_client(), broker.get_raw_client(), broker.get_data_client()
    is_open, mins_to_close = broker.market_status(client)
    if not is_open:
        log_event("Market closed - skipping news cycle.")
        return

    book = ledger_mod.load(raw)
    held_in_account = broker.account_qty(raw)
    journal.record_auto_exits(book, AGENT)
    prices: dict[str, float] = {}

    def price_of(sym: str) -> float:
        if sym not in prices:
            prices[sym] = broker.get_latest_price(sym, data_client)
        return prices[sym]

    # --- EXITS ---
    for acct_id, h in list(book.held_by(AGENT).items()):
        acct = book.accounts[acct_id]
        if acct.reserved:
            continue
        strat = strategies.for_account(acct_id)
        ex = strat.exits.get(AGENT)
        if ex is None:
            continue
        try:
            price = price_of(h.symbol)
            reason = risk.exit_reason(h, price, ex.stop, ex.target, ex.hold_days, mins_to_close=mins_to_close)
            if not reason:
                continue
            if h.protected and reason.startswith(("stop loss", "take profit")):
                continue  # Alpaca's own order sells this one
            qty = min(h.qty, held_in_account.get(h.symbol, 0.0))
            if qty <= 0:
                continue
            if h.protected and not broker.release_legs(raw, h.leg_ids):
                continue
            broker.sell(client, AGENT, acct_id, h.symbol, qty)
            held_in_account[h.symbol] = held_in_account.get(h.symbol, 0.0) - qty
            balance = book.note_sell(h, price)
            journal.record_exit(AGENT, acct_id, h.symbol, qty, h.avg_price, price, reason,
                                h.opened_at, balance, strat.name)
        except Exception as e:
            log_event(f"[News] Exit error for {h.symbol} ({acct_id}): {e}")

    # --- ENTRIES ---
    if mins_to_close < NO_NEW_ENTRIES_BEFORE_CLOSE_MIN:
        return
    try:
        articles = news.fetch(ALPACA_API_KEY, ALPACA_SECRET_KEY, minutes=60)
    except Exception as e:
        log_event(f"[News] Couldn't read the news feed: {e}")
        return
    try:
        have = {a.id for a in articles}
        articles += [a for a in _overnight_stories() if a.id not in have]
    except Exception as e:
        log_event(f"[News] Overnight scan failed: {e}")
    stories = [a for a in articles if news.about_one_stock(a) and (a.read.kinds or a.read.bad)]
    fresh = sum(1 for a in stories if a.age_min() <= 15)
    groups = [s for s in strategies.STRATEGIES if AGENT in s.exits and s.key in RULES]
    log_event(f"[News] {len(articles)} stories in the last hour, {len(stories)} with a clear event "
              f"({fresh} under 15 min) | {len(book.held_by(AGENT))} open news trades")

    seen = _load_seen()
    snaps: dict[str, dict] = {}
    tradable: dict[str, bool] = {}
    names: dict[str, str] = {}
    wrong = set()
    bought = 0
    for a in stories:                                   # newest first
        for sym in a.symbols:
            if not _stock_symbol(sym):
                continue
            wanted = [s for s in groups if f"{s.key}:{a.id}:{sym}" not in seen]
            if not wanted:
                continue
            if sym not in tradable:
                try:
                    asset = raw.get_asset(sym)
                    tradable[sym] = bool(asset.get("tradable")) and asset.get("exchange") not in ("OTC", None)
                    names[sym] = asset.get("name") or ""
                except Exception:
                    tradable[sym] = False
            if not tradable[sym]:
                continue
            if not news.names_company(a.headline, sym, names.get(sym, "")):
                wrong.add(f"{sym} ({names.get(sym, '')[:30]})")
                continue   # the headline is about a different company
            if sym not in snaps:
                snaps[sym] = broker.intraday_snapshot(sym, data_client)
            snap = snaps[sym]
            today = snap.get("today")
            for strat in wanted:
                rule = RULES[strat.key]
                if not rule.matches(a, snap):
                    continue
                seen[f"{strat.key}:{a.id}:{sym}"] = a.created.isoformat()
                if sym in book.symbols_in(strat.accounts):
                    continue
                acct = book.idle_account(strat.accounts, AGENT, strat.cap(AGENT))
                if acct is None:
                    continue
                try:
                    price = price_of(sym)
                    if price < max(MIN_PRICE, rule.min_price):
                        continue
                    ex = strat.exits[AGENT]
                    dollars = risk.trade_dollars(acct)
                    spent, protected = broker.buy_protected(
                        client, AGENT, acct.id, sym, dollars, price, price * (1 - ex.stop), price * (1 + ex.target),
                        allow_unprotected=not strat.protected_only)
                    if spent <= 0:
                        continue
                    balance_before = acct.cash
                    book.note_buy(acct, AGENT, sym, spent)
                    bought += 1
                    today_txt = f"{today:+.1%} today" if today is not None else "today's move n/a"
                    if snap.get("gap") is not None:
                        today_txt += f", opened {snap['gap']:+.1%}"
                    reasons = [f"news {a.age_min():.0f} min old: {a.short()}", a.explain(),
                               f"score {a.read.score:+d}", f"stock {today_txt}", f"rule: {rule.describe()}"]
                    if protected:
                        reasons.append("stop loss and take profit are placed at Alpaca, which sells within seconds of either")
                    journal.record_entry(AGENT, acct.id, sym, spent, price, 0.0, reasons,
                                         price * (1 - ex.stop), price * (1 + ex.target), ex.hold_days,
                                         balance_before, strat.name)
                except Exception as e:
                    log_event(f"[News] Buy error for {sym} ({strat.key}): {e}")
    _save_seen(seen)
    if wrong:
        log_event(f"[News] Skipped tags the headline doesn't name: {', '.join(sorted(wrong)[:8])}")
    if not bought:
        log_event("[News] No news trades this cycle.")
