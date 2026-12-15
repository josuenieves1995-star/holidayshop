"""
Separate $100 accounts, rebuilt from the bots' own Alpaca orders on every run.

The pool is split into NUM_ACCOUNTS mini-accounts (A01, A02, ...). Each starts with
$100, holds at most one trade at a time, and keeps its own gains and losses. Several
accounts may hold the same stock (different strategies testing the same signal). Every
bot order is tagged with its account, e.g. "tb-main-buy-A07-1a2b3c4d5e". Replaying
the filled orders gives each account's cash, open trade, finished trades and day
trades. Nothing has to survive between runs for this to be right.
"""
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import GetOrdersRequest
from alpaca.trading.enums import QueryOrderStatus
from alpaca.common.enums import Sort

from config import (
    ALPACA_API_KEY, ALPACA_SECRET_KEY, PAPER, ORDER_PREFIX, LEDGER_START, ACCOUNT_OPENED,
    NUM_ACCOUNTS, ACCOUNT_START, MIN_ORDER, STATE_DIR,
)

ET = ZoneInfo("America/New_York")
EPS = 1e-9
_ACCOUNT_RE = re.compile(r"^A\d{2,3}$")


def account_ids() -> list[str]:
    return [f"A{i:02d}" for i in range(1, NUM_ACCOUNTS + 1)]


def new_order_id(agent: str, side: str, account: str) -> str:
    return f"{ORDER_PREFIX}-{agent}-{side}-{account}-{uuid.uuid4().hex[:10]}"


def _parts(coid: str) -> list[str]:
    return (coid or "").split("-")


def _agent_of(coid: str) -> str | None:
    p = _parts(coid)
    return p[1] if len(p) >= 3 and p[0] == ORDER_PREFIX else None


def _account_of(coid: str) -> str | None:
    p = _parts(coid)
    return p[3] if len(p) >= 5 and _ACCOUNT_RE.match(p[3]) else None


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


@dataclass
class Holding:
    symbol: str
    agent: str
    account: str
    qty: float = 0.0
    cost: float = 0.0
    opened_at: datetime | None = None
    leg_ids: list = field(default_factory=list)   # open stop/target orders at Alpaca

    @property
    def protected(self) -> bool:
        """Alpaca holds this trade's stop loss and take profit."""
        return bool(self.leg_ids)

    @property
    def avg_price(self) -> float:
        return self.cost / self.qty if self.qty > EPS else 0.0


@dataclass
class ClosedTrade:
    account: str
    agent: str
    symbol: str
    opened_at: datetime | None
    closed_at: datetime
    qty: float
    cost: float
    proceeds: float
    balance_after: float
    auto_exit: str | None = None   # "stop" / "target" when Alpaca's own order sold it

    @property
    def pnl(self) -> float:
        return self.proceeds - self.cost

    @property
    def pnl_pct(self) -> float:
        return self.pnl / self.cost if self.cost else 0.0


@dataclass
class Account:
    id: str
    cash: float = ACCOUNT_START
    symbol: str | None = None        # open trade, if any
    reserved: bool = False           # has an unfilled order
    reserved_by: str | None = None   # bot that placed it
    trades: list = field(default_factory=list)      # ClosedTrade
    day_trades: list = field(default_factory=list)  # dates

    @property
    def busy(self) -> bool:
        return self.symbol is not None or self.reserved

    def day_trades_5d(self) -> int:
        cutoff = _business_days_ago(4).date()
        return sum(1 for d in self.day_trades if d >= cutoff)


@dataclass
class Ledger:
    accounts: dict                                     # id -> Account
    holdings: dict = field(default_factory=dict)       # account id -> Holding
    dropped: list = field(default_factory=list)        # holdings freed: shares no longer at Alpaca

    @property
    def cash(self) -> float:
        return sum(a.cash for a in self.accounts.values())

    @property
    def realized_pnl(self) -> float:
        return sum(t.pnl for a in self.accounts.values() for t in a.trades)

    @property
    def closed(self) -> list:
        return sorted((t for a in self.accounts.values() for t in a.trades), key=lambda t: t.closed_at)

    def held_by(self, agent: str) -> dict:
        """account id -> Holding for this bot's open trades."""
        return {a: h for a, h in self.holdings.items() if h.agent == agent}

    def symbols_in(self, account_ids) -> set:
        """Symbols held (or being bought) by any of these accounts."""
        ids = set(account_ids)
        return {self.accounts[a].symbol for a in ids if self.accounts[a].symbol}

    def holders_of(self, symbol: str) -> int:
        """How many accounts hold (or are buying) this stock."""
        return sum(1 for a in self.accounts.values() if a.symbol == symbol)

    def account_balance(self, acct: Account, prices: dict) -> float:
        h = self.holdings.get(acct.id)
        return acct.cash + (h.qty * prices.get(h.symbol, h.avg_price) if h else 0.0)

    def equity(self, prices: dict) -> float:
        return sum(self.account_balance(a, prices) for a in self.accounts.values())

    def idle_account(self, account_ids, agent: str, cap: int) -> Account | None:
        """An idle account with money among `account_ids`, if this bot hasn't used up its
        `cap` accounts there. Prefers the account with the fewest trades."""
        ids = [i for i in account_ids if i in self.accounts]
        used = sum(1 for i in ids
                   if ((h := self.holdings.get(i)) and h.agent == agent) or self.accounts[i].reserved_by == agent)
        if used >= cap:
            return None
        idle = [self.accounts[i] for i in ids
                if not self.accounts[i].busy and self.accounts[i].cash >= MIN_ORDER]
        return min(idle, key=lambda a: (len(a.trades), a.id)) if idle else None

    # -- local updates after the bot places an order in this run --
    def note_buy(self, acct: Account, agent: str, symbol: str, dollars: float):
        acct.cash -= dollars
        acct.reserved = True
        acct.reserved_by = agent
        acct.symbol = symbol

    def note_sell(self, h: Holding, price: float) -> float:
        """Record a sale placed this run; returns the account's balance afterwards."""
        acct = self.accounts[h.account]
        acct.cash += h.qty * price
        acct.symbol = None
        if opened_today(h):
            acct.day_trades.append(datetime.now(ET).date())
        self.holdings.pop(h.account, None)
        return acct.cash


def _raw_client() -> TradingClient:
    # raw_data avoids alpaca-py validation errors on fields it doesn't know yet.
    return TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=PAPER, raw_data=True)


_OPEN_STATUSES = {"new", "accepted", "held", "pending_new", "partially_filled", "accepted_for_bidding",
                  "pending_cancel", "pending_replace", "calculated"}


def _fetch_orders(client: TradingClient, status: QueryOrderStatus, nested: bool,
                  since: datetime | None = None) -> list[dict]:
    """Every order since LEDGER_START (or `since`), read in time windows. A window that comes back full
    (400+ orders, legs included) is split in half and read again, so nothing depends on how Alpaca sorts or
    pages the list. Windows overlap by a second and duplicates are dropped."""
    start = since or _ts(LEDGER_START)
    end = datetime.now(timezone.utc) + timedelta(minutes=5)
    out, seen = [], set()

    def grab(a, b):
        batch = client.get_orders(GetOrdersRequest(
            status=status, after=a - timedelta(seconds=1), until=b + timedelta(seconds=1),
            direction=Sort.ASC, limit=500, nested=nested,
        )) or []
        # With bracket legs nested in, Alpaca cuts the list short before 500 top-level orders,
        # so treat anything near the limit (legs included) as full and split the window.
        size = len(batch) + sum(len(o.get("legs") or []) for o in batch)
        if size >= 400 and b - a > timedelta(seconds=2):
            mid = a + (b - a) / 2
            grab(a, mid)
            grab(mid, b)
            return
        for o in batch:
            if o["id"] not in seen:
                seen.add(o["id"])
                out.append(o)

    grab(start, end)
    out.sort(key=lambda o: o.get("submitted_at") or "")
    return out


# ---- order cache (Dec 14) -------------------------------------------------------------------
# Reading the whole order history every cycle took ~2 minutes per agent (the account also holds
# tens of thousands of crypto orders), so the stock bots only checked about every 5-6 minutes.
# Bot orders are kept in state/orders_cache.json; each cycle reads only the last ~3 hours from
# Alpaca, plus any older bot order that wasn't finished yet (e.g. a bracket whose
# stop/target is still waiting), fetched by id. Delete the file to force a full re-read.
ORDER_CACHE = os.path.join(STATE_DIR, "orders_cache.json")
CACHE_VERSION = 1
_FINAL = {"filled", "canceled", "expired", "rejected", "replaced"}
_KEEP = ("id", "client_order_id", "symbol", "side", "status", "filled_qty", "filled_avg_price", "filled_at",
         "submitted_at", "type", "order_class", "limit_price", "stop_price", "notional", "qty")


def _slim(o: dict) -> dict:
    d = {k: o.get(k) for k in _KEEP}
    d["legs"] = [{k: leg.get(k) for k in _KEEP} for leg in (o.get("legs") or [])]
    return d


def _finished(o: dict) -> bool:
    return o.get("status") in _FINAL and all(leg.get("status") in _FINAL for leg in o.get("legs") or [])


def _cached_orders(client: TradingClient) -> list[dict]:
    """All bot orders since LEDGER_START (nested legs included), using the cache when it's valid."""
    from alpaca.trading.requests import GetOrderByIdRequest
    cache = {}
    try:
        with open(ORDER_CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        pass
    valid = cache.get("version") == CACHE_VERSION and cache.get("start") == LEDGER_START and cache.get("until")
    orders = {o["id"]: o for o in cache.get("orders", [])} if valid else {}
    since = _ts(cache["until"]) - timedelta(hours=1) if valid else None
    fresh = [o for o in _fetch_orders(client, QueryOrderStatus.ALL, nested=True, since=since)
             if _agent_of(o.get("client_order_id"))]
    fresh_ids = set()
    for o in fresh:
        orders[o["id"]] = _slim(o)
        fresh_ids.add(o["id"])
    for oid, o in list(orders.items()):
        if oid in fresh_ids or _finished(o):
            continue
        try:   # an older order that was still working: read its current state
            orders[oid] = _slim(client.get_order_by_id(oid, GetOrderByIdRequest(nested=True)))
        except Exception as e:
            print(f"(couldn't refresh order {oid}: {e})")
    try:
        tmp = ORDER_CACHE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": CACHE_VERSION, "start": LEDGER_START,
                       "until": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),
                       "orders": list(orders.values())}, f)
        os.replace(tmp, ORDER_CACHE)
    except OSError as e:
        print(f"(couldn't save the order cache: {e})")
    return sorted(orders.values(), key=lambda o: o.get("submitted_at") or "")


def _bot_orders(client: TradingClient, status: QueryOrderStatus = QueryOrderStatus.ALL) -> list[dict]:
    """All bot orders since LEDGER_START, oldest first. The stop/target legs of bracket
    orders are listed too, carrying their parent's tag so they map to its account."""
    orders = _cached_orders(client) if status == QueryOrderStatus.ALL else _fetch_orders(client, status, nested=True)
    out, seen = [], set()
    for o in orders:
        if not _agent_of(o.get("client_order_id")) or o["id"] in seen:
            continue
        seen.add(o["id"])
        out.append(o)
        for leg in o.get("legs") or []:
            out.append(dict(leg, client_order_id=o["client_order_id"], _leg=True))
    return out


def _business_days_ago(n: int) -> datetime:
    d = datetime.now(ET).date()
    while n > 0:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return datetime(d.year, d.month, d.day, tzinfo=ET)


def _open_at(acct_id: str, when: datetime) -> bool:
    """False for an order placed before the account existed (accounts added later start empty)."""
    start = ACCOUNT_OPENED.get(acct_id)
    return start is None or when >= _ts(start)


def _drop_missing(book: Ledger, client: TradingClient):
    """Free holdings whose shares are no longer at Alpaca (an older order mix-up sold them under
    another account). Without this an account would wait forever on a stock it doesn't own.
    The money goes back at cost, so no fake gain or loss is recorded."""
    try:
        held = {p["symbol"]: float(p["qty"]) for p in client.get_all_positions()}
    except Exception as e:  # never block a run on this check
        print(f"(position check skipped: {e})")
        return
    by_sym: dict[str, list] = {}
    for h in book.holdings.values():
        by_sym.setdefault(h.symbol, []).append(h)
    for sym, hs in by_sym.items():
        left = held.get(sym, 0.0)
        for h in sorted(hs, key=lambda x: x.opened_at or datetime.min.replace(tzinfo=ET), reverse=True):
            if left >= h.qty * 0.99 - EPS:
                left -= h.qty
                continue
            acct = book.accounts[h.account]
            acct.cash += h.cost
            acct.symbol = None
            book.dropped.append(h)
            del book.holdings[h.account]
            print(f"{h.account}: {h.symbol} isn't at Alpaca anymore - account freed (money back at cost)")


def load(client: TradingClient | None = None) -> Ledger:
    client = client or _raw_client()
    accounts = {i: Account(i) for i in account_ids()}
    book = Ledger(accounts=accounts)

    orders = _bot_orders(client)
    filled = [o for o in orders
              if o.get("status") not in _OPEN_STATUSES and float(o.get("filled_qty") or 0) > 0]
    filled.sort(key=lambda o: o.get("filled_at") or o["submitted_at"])

    for o in filled:
        sym, side, coid = o["symbol"], o["side"], o["client_order_id"]
        qty, px = float(o["filled_qty"]), float(o["filled_avg_price"])
        when = _ts(o.get("filled_at") or o["submitted_at"])
        tagged = _account_of(coid)

        if side == "buy":
            acct_id = tagged if tagged in accounts and _open_at(tagged, when) else None
            h = book.holdings.get(acct_id) if acct_id else None
            if h is not None and h.symbol != sym:
                acct_id, h = None, None          # account busy with another stock: treat as untagged
            if acct_id is None:
                # Orders from before accounts existed: give them the first idle account.
                acct_id = next((a.id for a in accounts.values()
                                if a.id not in book.holdings and _open_at(a.id, when)), None)
                if acct_id is None:
                    continue
            if h is None:
                h = book.holdings[acct_id] = Holding(sym, _agent_of(coid), acct_id, opened_at=when)
                accounts[acct_id].symbol = sym
            h.qty += qty
            h.cost += qty * px
            accounts[acct_id].cash -= qty * px
            continue

        # Sell: the tagged account, or (older untagged orders) the account holding this stock.
        h = book.holdings.get(tagged) if tagged else None
        if h is None or h.symbol != sym:
            h = next((x for x in book.holdings.values() if x.symbol == sym), None)
        if h is None or h.qty <= EPS:
            continue
        acct = accounts[h.account]
        sell_qty = min(qty, h.qty)
        cost = h.cost * (sell_qty / h.qty)
        h.cost -= cost
        h.qty -= sell_qty
        acct.cash += sell_qty * px
        if h.qty <= EPS:
            acct.trades.append(ClosedTrade(
                h.account, h.agent, sym, h.opened_at, when, sell_qty,
                cost + h.cost, sell_qty * px, acct.cash,
                ("stop" if "stop" in (o.get("type") or "") else "target") if o.get("_leg") else None,
            ))
            if h.opened_at and h.opened_at.astimezone(ET).date() == when.astimezone(ET).date():
                acct.day_trades.append(when.astimezone(ET).date())
            acct.symbol = None
            del book.holdings[h.account]

    _drop_missing(book, client)

    # Stop/target orders still waiting at Alpaca (their buy already filled).
    for o in orders:
        if o.get("_leg") and o.get("status") in _OPEN_STATUSES:
            h = book.holdings.get(_account_of(o["client_order_id"]) or "")
            if h is not None and h.symbol == o["symbol"]:
                h.leg_ids.append(o["id"])

    # Orders that haven't filled yet keep their account busy and their money set aside.
    for o in orders:
        if o.get("_leg") or o.get("status") not in _OPEN_STATUSES:
            continue
        acct = accounts.get(_account_of(o["client_order_id"]) or "")
        if acct is None:
            continue
        acct.reserved = True
        acct.reserved_by = _agent_of(o["client_order_id"])
        if o["side"] == "buy":
            acct.symbol = acct.symbol or o["symbol"]
            acct.cash -= float(o.get("notional") or 0) or float(o.get("qty") or 0) * float(o.get("limit_price") or 0)
    return book


def trading_days_held(opened_at: datetime | None) -> int:
    if opened_at is None:
        return 0
    d, today, n = opened_at.astimezone(ET).date(), datetime.now(ET).date(), 0
    while d < today:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return n


def opened_today(h: Holding) -> bool:
    return h.opened_at is not None and h.opened_at.astimezone(ET).date() == datetime.now(ET).date()
