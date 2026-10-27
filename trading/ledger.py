"""
The bots' shared budget pool, rebuilt from their own Alpaca orders on every run.

Every bot order gets a client_order_id like "tb-main-buy-1a2b3c4d". Replaying the
filled ones gives the bots' cash, open holdings (with cost basis and entry time)
and recent day trades. Nothing has to survive between runs for this to be right.
"""
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import GetOrdersRequest
from alpaca.trading.enums import QueryOrderStatus
from alpaca.common.enums import Sort

from config import (
    ALPACA_API_KEY, ALPACA_SECRET_KEY, PAPER, BUDGET, ORDER_PREFIX, LEDGER_START,
)

ET = ZoneInfo("America/New_York")
EPS = 1e-9


def new_order_id(agent: str, side: str) -> str:
    return f"{ORDER_PREFIX}-{agent}-{side}-{uuid.uuid4().hex[:10]}"


def _agent_of(coid: str) -> str | None:
    parts = (coid or "").split("-")
    if len(parts) >= 3 and parts[0] == ORDER_PREFIX:
        return parts[1]
    return None


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


@dataclass
class Holding:
    symbol: str
    agent: str
    qty: float = 0.0
    cost: float = 0.0
    opened_at: datetime | None = None

    @property
    def avg_price(self) -> float:
        return self.cost / self.qty if self.qty > EPS else 0.0


@dataclass
class Ledger:
    cash: float
    realized_pnl: float
    holdings: dict = field(default_factory=dict)      # symbol -> Holding
    pending: dict = field(default_factory=dict)       # symbol -> agent (open orders)
    day_trades_5d: int = 0

    def held_by(self, agent: str) -> dict:
        return {s: h for s, h in self.holdings.items() if h.agent == agent}

    def equity(self, prices: dict) -> float:
        return self.cash + sum(h.qty * prices.get(s, h.avg_price) for s, h in self.holdings.items())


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
    filled = [o for o in _bot_orders(client, QueryOrderStatus.CLOSED) if float(o.get("filled_qty") or 0) > 0]
    filled.sort(key=lambda o: o.get("filled_at") or o["submitted_at"])

    cash, realized = BUDGET, 0.0
    holdings: dict[str, Holding] = {}
    buys_by_day: set[tuple[str, object]] = set()
    day_trades: list[tuple[str, object]] = []

    for o in filled:
        sym, side = o["symbol"], o["side"]
        qty, px = float(o["filled_qty"]), float(o["filled_avg_price"])
        when = _ts(o.get("filled_at") or o["submitted_at"])
        day = when.astimezone(ET).date()
        h = holdings.get(sym)

        if side == "buy":
            if h is None or h.qty <= EPS:
                h = holdings[sym] = Holding(sym, _agent_of(o["client_order_id"]), opened_at=when)
            h.qty += qty
            h.cost += qty * px
            cash -= qty * px
            buys_by_day.add((sym, day))
        elif h is not None and h.qty > EPS:
            sell_qty = min(qty, h.qty)
            removed = h.cost * (sell_qty / h.qty)
            realized += sell_qty * px - removed
            h.cost -= removed
            h.qty -= sell_qty
            cash += sell_qty * px
            if (sym, day) in buys_by_day:
                day_trades.append((sym, day))
            if h.qty <= EPS:
                del holdings[sym]

    # Money tied up in orders that haven't filled yet.
    pending = {}
    for o in _bot_orders(client, QueryOrderStatus.OPEN):
        pending[o["symbol"]] = _agent_of(o["client_order_id"])
        if o["side"] == "buy":
            cash -= float(o.get("notional") or 0) or float(o.get("qty") or 0) * float(o.get("limit_price") or 0)

    cutoff = _business_days_ago(4).date()  # today + previous 4 trading days
    recent_day_trades = sum(1 for _, d in day_trades if d >= cutoff)
    return Ledger(cash=cash, realized_pnl=realized, holdings=holdings,
                  pending=pending, day_trades_5d=recent_day_trades)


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
