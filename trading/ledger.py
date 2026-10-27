"""
Separate $100 accounts, rebuilt from the bots' own Alpaca orders on every run.

The pool is split into NUM_ACCOUNTS mini-accounts (A01, A02, ...). Each starts with
$100, holds at most one trade at a time, and keeps its own gains and losses. Every
bot buy is tagged with its account, e.g. "tb-main-buy-A07-1a2b3c4d5e". Replaying
the filled orders gives each account's cash, open trade, finished trades and day
trades. Nothing has to survive between runs for this to be right.
"""
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import GetOrdersRequest
from alpaca.trading.enums import QueryOrderStatus
from alpaca.common.enums import Sort

from config import (
    ALPACA_API_KEY, ALPACA_SECRET_KEY, PAPER, ORDER_PREFIX, LEDGER_START,
    NUM_ACCOUNTS, ACCOUNT_START, MIN_ORDER,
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
    holdings: dict = field(default_factory=dict)       # symbol -> Holding
    pending: dict = field(default_factory=dict)        # symbol -> agent (open orders)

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
        return {s: h for s, h in self.holdings.items() if h.agent == agent}

    def account_balance(self, acct: Account, prices: dict) -> float:
        h = self.holdings.get(acct.symbol) if acct.symbol else None
        return acct.cash + (h.qty * prices.get(h.symbol, h.avg_price) if h else 0.0)

    def equity(self, prices: dict) -> float:
        return sum(self.account_balance(a, prices) for a in self.accounts.values())

    def free_account(self) -> Account | None:
        """An idle account with money, preferring the one with the fewest trades so
        every account builds up a similar amount of history."""
        idle = [a for a in self.accounts.values() if not a.busy and a.cash >= MIN_ORDER]
        return min(idle, key=lambda a: (len(a.trades), a.id)) if idle else None

    # -- local updates after the bot places an order in this run --
    def note_buy(self, acct: Account, agent: str, symbol: str, dollars: float):
        acct.cash -= dollars
        acct.reserved = True
        self.pending[symbol] = agent

    def note_sell(self, h: Holding, price: float) -> float:
        """Record a sale placed this run; returns the account's balance afterwards."""
        acct = self.accounts[h.account]
        acct.cash += h.qty * price
        acct.symbol = None
        if opened_today(h):
            acct.day_trades.append(datetime.now(ET).date())
        self.holdings.pop(h.symbol, None)
        return acct.cash


def _raw_client() -> TradingClient:
    # raw_data avoids alpaca-py validation errors on fields it doesn't know yet.
    return TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=PAPER, raw_data=True)


def _bot_orders(client: TradingClient, status: QueryOrderStatus) -> list[dict]:
    """All bot orders since LEDGER_START, oldest first."""
    orders, after = [], _ts(LEDGER_START)
    while True:
        batch = client.get_orders(GetOrdersRequest(
            status=status, after=after, direction=Sort.ASC, limit=500, nested=False,
        ))
        if not batch:
            break
        orders.extend(batch)
        if len(batch) < 500:
            break
        after = _ts(batch[-1]["submitted_at"])
    return [o for o in orders if _agent_of(o.get("client_order_id"))]


def _business_days_ago(n: int) -> datetime:
    d = datetime.now(ET).date()
    while n > 0:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return datetime(d.year, d.month, d.day, tzinfo=ET)


def load(client: TradingClient | None = None) -> Ledger:
    client = client or _raw_client()
    accounts = {i: Account(i) for i in account_ids()}
    book = Ledger(accounts=accounts)

    filled = [o for o in _bot_orders(client, QueryOrderStatus.CLOSED) if float(o.get("filled_qty") or 0) > 0]
    filled.sort(key=lambda o: o.get("filled_at") or o["submitted_at"])

    for o in filled:
        sym, side = o["symbol"], o["side"]
        qty, px = float(o["filled_qty"]), float(o["filled_avg_price"])
        when = _ts(o.get("filled_at") or o["submitted_at"])
        h = book.holdings.get(sym)

        if side == "buy":
            if h is None:
                acct_id = _account_of(o["client_order_id"])
                if acct_id not in accounts or accounts[acct_id].symbol:
                    # Orders from before accounts existed: give them the first idle account.
                    acct_id = next((a.id for a in accounts.values() if not a.symbol), None)
                    if acct_id is None:
                        continue
                h = book.holdings[sym] = Holding(sym, _agent_of(o["client_order_id"]), acct_id, opened_at=when)
                accounts[acct_id].symbol = sym
            h.qty += qty
            h.cost += qty * px
            accounts[h.account].cash -= qty * px
        elif h is not None and h.qty > EPS:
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
                ))
                if h.opened_at and h.opened_at.astimezone(ET).date() == when.astimezone(ET).date():
                    acct.day_trades.append(when.astimezone(ET).date())
                acct.symbol = None
                del book.holdings[sym]

    # Orders that haven't filled yet keep their account busy and their money set aside.
    for o in _bot_orders(client, QueryOrderStatus.OPEN):
        book.pending[o["symbol"]] = _agent_of(o["client_order_id"])
        acct = accounts.get(_account_of(o["client_order_id"]) or "")
        if o["side"] == "buy" and acct is not None:
            acct.reserved = True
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
