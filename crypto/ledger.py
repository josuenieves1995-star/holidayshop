"""
Separate $100 crypto accounts (C01-C60), rebuilt from the crypto bot's own Alpaca orders
on every run. Every order is tagged with its account, e.g. "cb-C1-buy-C07-1a2b3c4d5e".
A 0.25% fee per buy and per sell is charged in the bookkeeping (config.FEE).
"""
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import GetOrdersRequest
from alpaca.trading.enums import QueryOrderStatus
from alpaca.common.enums import Sort

from config import (
    ALPACA_API_KEY, ALPACA_SECRET_KEY, PAPER, ORDER_PREFIX, LEDGER_START,
    NUM_ACCOUNTS, ACCOUNT_START, MIN_ORDER, FEE, ACCOUNT_RESETS, STATE_DIR,
)

EPS = 1e-12
_ACCOUNT_RE = re.compile(r"^C\d{2,3}$")


def account_ids() -> list[str]:
    return [f"C{i:02d}" for i in range(1, NUM_ACCOUNTS + 1)]


def new_order_id(strategy: str, side: str, account: str) -> str:
    return f"{ORDER_PREFIX}-{strategy}-{side}-{account}-{uuid.uuid4().hex[:10]}"


def pair(symbol: str) -> str:
    """'BTCUSD' or 'BTC/USD' -> 'BTC/USD' (positions drop the slash, orders keep it)."""
    if "/" in symbol:
        return symbol
    return symbol[:-3] + "/" + symbol[-3:] if symbol.endswith("USD") else symbol


def _parts(coid: str) -> list[str]:
    return (coid or "").split("-")


def _is_bot(coid: str) -> bool:
    return _parts(coid)[0] == ORDER_PREFIX


def _side_of(coid: str) -> str | None:
    p = _parts(coid)
    return p[2] if len(p) >= 5 else None


def _account_of(coid: str) -> str | None:
    p = _parts(coid)
    return p[3] if len(p) >= 5 and _ACCOUNT_RE.match(p[3]) else None


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


@dataclass
class Holding:
    symbol: str
    account: str
    qty: float = 0.0
    cost: float = 0.0              # dollars paid including the buy fee
    opened_at: datetime | None = None
    key: str | None = None          # rules it bought under (a follower keeps the rules it copied)
    tp_id: str | None = None        # take-profit order waiting at Alpaca
    tp_qty: float = 0.0
    sl_id: str | None = None        # stop-loss order waiting at Alpaca
    sl_qty: float = 0.0
    sl_limit: float = 0.0           # its limit price (the stop sells no lower than this)
    last_buy_at: datetime | None = None   # latest buy fill (safety check in bot.py)
    last_buy_px: float = 0.0

    @property
    def guard_ids(self) -> list:
        """Exit orders of this trade waiting at Alpaca."""
        return [i for i in (self.tp_id, self.sl_id) if i]

    @property
    def guard_qty(self) -> float:
        return self.tp_qty + self.sl_qty

    @property
    def avg_price(self) -> float:
        return self.cost / self.qty if self.qty > EPS else 0.0

    def value(self, price: float) -> float:
        """What selling now would bring in, after the sell fee."""
        return self.qty * price * (1 - FEE)


@dataclass
class ClosedTrade:
    account: str
    symbol: str
    opened_at: datetime | None
    closed_at: datetime
    qty: float
    cost: float
    proceeds: float
    balance_after: float
    auto_exit: str | None = None   # "target" when Alpaca's take-profit order sold it
    key: str | None = None         # rules it bought under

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
    symbol: str | None = None
    reserved: bool = False
    trades: list = field(default_factory=list)

    @property
    def busy(self) -> bool:
        return self.symbol is not None or self.reserved


@dataclass
class Ledger:
    accounts: dict
    holdings: dict = field(default_factory=dict)   # account id -> Holding
    dropped: list = field(default_factory=list)    # holdings freed: coins no longer at Alpaca
    orphans: list = field(default_factory=list)    # exit orders whose account no longer holds that coin

    def balance(self, acct: Account, prices: dict) -> float:
        h = self.holdings.get(acct.id)
        return acct.cash + (h.value(prices.get(h.symbol, h.avg_price)) if h else 0.0)

    def equity(self, prices: dict) -> float:
        return sum(self.balance(a, prices) for a in self.accounts.values())

    @property
    def closed(self) -> list:
        return sorted((t for a in self.accounts.values() for t in a.trades), key=lambda t: t.closed_at)

    def symbols_in(self, account_ids) -> set:
        return {self.accounts[a].symbol for a in account_ids if self.accounts[a].symbol}

    def idle_account(self, account_ids) -> Account | None:
        idle = [self.accounts[a] for a in account_ids
                if not self.accounts[a].busy and self.accounts[a].cash >= MIN_ORDER]
        return min(idle, key=lambda a: (len(a.trades), a.id)) if idle else None

    def note_buy(self, acct: Account, symbol: str, dollars: float):
        acct.cash -= dollars
        acct.reserved = True
        acct.symbol = symbol

    def note_sell(self, h: Holding, price: float) -> float:
        acct = self.accounts[h.account]
        acct.cash += h.value(price)
        acct.symbol = None
        self.holdings.pop(h.account, None)
        return acct.cash


def raw_client() -> TradingClient:
    return TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=PAPER, raw_data=True)


def _fetch_orders(client: TradingClient, status: QueryOrderStatus, nested: bool,
                  since: datetime | None = None) -> list[dict]:
    """Every order since LEDGER_START, read in time windows. A window that comes back full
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


def _before_reset(o: dict) -> bool:
    """An order from before its account was restarted at $100 (see config.ACCOUNT_RESETS)."""
    reset = ACCOUNT_RESETS.get(_account_of(o.get("client_order_id")) or "")
    return bool(reset) and _ts(o["submitted_at"]) < _ts(reset)


# ---- order cache (Dec 14) -------------------------------------------------------------------
# Reading every closed order since Nov 7 took minutes per cycle (tens of thousands of orders), so
# the bot checked about every 3.5 minutes instead of every 30 seconds. Closed bot orders are kept
# in state/orders_cache.json; each cycle reads only the last 2 hours of closed orders, plus, by id,
# any older order that was still open last cycle and has closed since. Delete the file to re-read.
ORDER_CACHE = os.path.join(STATE_DIR, "orders_cache.json")
CACHE_VERSION = 1
_CLOSED_STATUSES = {"filled", "canceled", "expired", "rejected", "replaced", "done_for_day"}
_KEEP = ("id", "client_order_id", "symbol", "side", "status", "filled_qty", "filled_avg_price", "filled_at",
         "submitted_at", "type", "limit_price", "stop_price", "notional", "qty")


def _slim(o: dict) -> dict:
    return {k: o.get(k) for k in _KEEP}


def _closed_bot_orders(client: TradingClient) -> list[dict]:
    cache = {}
    try:
        with open(ORDER_CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        pass
    valid = cache.get("version") == CACHE_VERSION and cache.get("start") == LEDGER_START and cache.get("until")
    closed = {o["id"]: o for o in cache.get("closed", [])} if valid else {}
    since = _ts(cache["until"]) - timedelta(hours=1) if valid else None
    for o in _fetch_orders(client, QueryOrderStatus.CLOSED, nested=False, since=since):
        if _is_bot(o.get("client_order_id")):
            closed[o["id"]] = _slim(o)
    open_now = {o["id"] for o in _fetch_orders(client, QueryOrderStatus.OPEN, nested=False)
                if _is_bot(o.get("client_order_id"))}
    for oid in cache.get("open_ids", []) if valid else []:
        if oid in open_now or oid in closed:
            continue
        try:   # was open last time, submitted before the window, closed since: read it by id
            o = client.get_order_by_id(oid)
            if o.get("status") in _CLOSED_STATUSES:
                closed[oid] = _slim(o)
            else:
                open_now.add(oid)
        except Exception as e:
            print(f"(couldn't refresh order {oid}: {e})")
            open_now.add(oid)
    try:
        tmp = ORDER_CACHE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": CACHE_VERSION, "start": LEDGER_START,
                       "until": (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),
                       "closed": list(closed.values()), "open_ids": sorted(open_now)}, f)
        os.replace(tmp, ORDER_CACHE)
    except OSError as e:
        print(f"(couldn't save the order cache: {e})")
    return sorted(closed.values(), key=lambda o: o.get("submitted_at") or "")


def _bot_orders(client: TradingClient, status: QueryOrderStatus) -> list[dict]:
    if status == QueryOrderStatus.CLOSED:
        orders = _closed_bot_orders(client)
    else:
        orders = _fetch_orders(client, status, nested=False)
    orders = [o for o in orders if not _before_reset(o)]
    return [o for o in orders if _is_bot(o.get("client_order_id"))]


def load(client: TradingClient | None = None) -> Ledger:
    client = client or raw_client()
    accounts = {i: Account(i) for i in account_ids()}
    book = Ledger(accounts=accounts)

    filled = [o for o in _bot_orders(client, QueryOrderStatus.CLOSED) if float(o.get("filled_qty") or 0) > 0]
    filled.sort(key=lambda o: o.get("filled_at") or o["submitted_at"])

    freed = _load_freed()
    for o in filled:
        acct_id = _account_of(o["client_order_id"])
        if acct_id not in accounts:
            continue
        acct = accounts[acct_id]
        sym = pair(o["symbol"])
        qty, px = float(o["filled_qty"]), float(o["filled_avg_price"])
        when = _ts(o.get("filled_at") or o["submitted_at"])
        h = book.holdings.get(acct_id)

        if o["side"] == "buy":
            if h is not None and h.symbol == sym and _freed_key(h) in freed:
                # This holding was freed earlier (its coins were gone from Alpaca) and refunded
                # at cost. A new buy is a new trade: never merge it into the old one. Merging
                # gave the new trade the old, higher average price, so the bot saw an instant
                # stop loss and sold every 30 seconds (Dec 17-22: ~830 buy/sell loops, -$450).
                acct.cash += h.cost
                acct.symbol = None
                del book.holdings[acct_id]
                h = None
            if h is None or h.symbol != sym:
                h = book.holdings[acct_id] = Holding(sym, acct_id, opened_at=when,
                                                     key=_parts(o["client_order_id"])[1])
                acct.symbol = sym
            cost = qty * px * (1 + FEE)
            h.last_buy_at, h.last_buy_px = when, px
            h.qty += qty
            h.cost += cost
            acct.cash -= cost
        elif h is not None and h.symbol == sym and h.qty > EPS:
            sell_qty = min(qty, h.qty)
            cost = h.cost * (sell_qty / h.qty)
            proceeds = sell_qty * px * (1 - FEE)
            h.cost -= cost
            h.qty -= sell_qty
            acct.cash += proceeds
            # A leftover worth under a cent, or under 1% of the coins, is rounding / fee
            # dust: treat the trade as closed.
            if h.qty <= EPS or h.qty * px < 0.01 or h.qty < 0.01 * (h.qty + sell_qty):
                acct.trades.append(ClosedTrade(acct_id, sym, h.opened_at, when, sell_qty,
                                               cost + h.cost, proceeds, acct.cash,
                                               {"tp": "target", "sl": "stop"}.get(_side_of(o["client_order_id"])),
                                               h.key))
                acct.symbol = None
                del book.holdings[acct_id]
        elif o["side"] == "sell":
            # A sale of a coin the books lost track of (e.g. after a missed order): the money
            # still belongs to this account, so credit it.
            acct.cash += qty * px * (1 - FEE)
            print(f"[Crypto] {acct_id}: credited an untracked {sym} sale (${qty * px:.2f})")

    for o in _bot_orders(client, QueryOrderStatus.OPEN):
        acct = accounts.get(_account_of(o["client_order_id"]) or "")
        if acct is None:
            continue
        side = _side_of(o["client_order_id"])
        if side in ("tp", "sl"):
            # An exit waiting at Alpaca: the trade stays open and the bot checks the other side.
            h = book.holdings.get(acct.id)
            if h is not None and h.symbol == pair(o["symbol"]):
                if side == "tp":
                    h.tp_id, h.tp_qty = o["id"], float(o.get("qty") or 0)
                else:
                    h.sl_id, h.sl_qty = o["id"], float(o.get("qty") or 0)
                    h.sl_limit = float(o.get("limit_price") or 0)
            else:
                # The account's books moved on to another coin while this exit order still
                # holds real coins: the bot sells them for the account (credited when it fills).
                book.orphans.append((acct.id, pair(o["symbol"]), o["id"],
                                     float(o.get("qty") or 0) - float(o.get("filled_qty") or 0),
                                     _parts(o["client_order_id"])[1]))
            continue
        acct.reserved = True
        if o["side"] == "buy":
            acct.symbol = acct.symbol or pair(o["symbol"])
            acct.cash -= (float(o.get("notional") or 0)
                          or float(o.get("qty") or 0) * float(o.get("limit_price") or 0)) * (1 + FEE)
    _drop_missing(book, client)
    return book


FREED_PATH = os.path.join(STATE_DIR, "freed_holdings.json")


def _freed_key(h: Holding) -> str:
    return f"{h.account}|{h.symbol}|{h.opened_at.isoformat() if h.opened_at else ''}"


def _load_freed() -> set:
    try:
        with open(FREED_PATH, encoding="utf-8") as f:
            return set(json.load(f))
    except (OSError, ValueError):
        return set()


def _remember_freed(h: Holding):
    keys = _load_freed() | {_freed_key(h)}
    try:
        tmp = FREED_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(sorted(keys), f)
        os.replace(tmp, FREED_PATH)
    except OSError as e:
        print(f"(couldn't save freed holdings: {e})")


def _drop_missing(book: Ledger, client: TradingClient):
    """Free holdings whose coins are no longer in the Alpaca account (another account's sale
    used them). Without this the account keeps trying to sell coins it doesn't have and can
    never trade again. Newest holdings keep the coins; the money goes back at cost, so no
    fake gain or loss is recorded."""
    try:
        held = account_qty(client)
    except Exception as e:  # never block a run on this check
        print(f"[Crypto] (position check skipped: {e})")
        return
    by_sym: dict[str, list] = {}
    now = datetime.now(timezone.utc)
    for h in book.holdings.values():
        by_sym.setdefault(h.symbol, []).append(h)
    # Only a holding that has no exit order at Alpaca (an accepted exit order proves the coins
    # are there) and is over 2 hours old can be freed: a sale filling between the two Alpaca
    # reads makes the account look short for a moment, and that must never free a real trade.
    for sym, hs in by_sym.items():
        left = held.get(sym, 0.0)
        for h in sorted(hs, key=lambda x: x.opened_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True):
            if left >= h.qty * 0.99 - EPS or h.guard_ids or (h.opened_at and now - h.opened_at < timedelta(hours=2)):
                left -= h.qty
                continue
            acct = book.accounts[h.account]
            acct.cash += h.cost
            acct.symbol = None
            book.dropped.append(h)
            _remember_freed(h)
            del book.holdings[h.account]
            print(f"[Crypto] {h.account}: {sym} isn't in the Alpaca account anymore - account freed "
                  f"(${h.cost:.2f} back at cost)")


def account_qty(client: TradingClient) -> dict[str, float]:
    """Coins actually held in the Alpaca account, keyed 'BTC/USD'."""
    return {pair(p["symbol"]): float(p["qty"]) for p in client.get_all_positions()
            if p.get("asset_class") == "crypto"}


def hours_held(h: Holding) -> float:
    if h.opened_at is None:
        return 0.0
    return (datetime.now(h.opened_at.tzinfo) - h.opened_at).total_seconds() / 3600


def stale_reset_orders(client: TradingClient) -> list[str]:
    """Open orders left over from before an account's reset (to cancel)."""
    out = []
    for o in _fetch_orders(client, QueryOrderStatus.OPEN, nested=False):
        if _is_bot(o.get("client_order_id")) and _before_reset(o):
            out.append(o["id"])
    return out
