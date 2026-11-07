import math

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockLatestTradeRequest
from config import ALPACA_API_KEY, ALPACA_SECRET_KEY, PAPER
from ledger import new_order_id


def get_client() -> TradingClient:
    return TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=PAPER)


def get_raw_client() -> TradingClient:
    """Returns plain dicts; immune to alpaca-py not knowing new field values."""
    return TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=PAPER, raw_data=True)


def get_data_client() -> StockHistoricalDataClient:
    return StockHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY)


def market_status(client: TradingClient) -> tuple[bool, float]:
    """(is_open, minutes_until_close) from Alpaca's clock - no time zone guessing."""
    c = client.get_clock()
    return bool(c.is_open), (c.next_close - c.timestamp).total_seconds() / 60


def account_qty(raw_client: TradingClient) -> dict[str, float]:
    """Shares actually held in the account, per symbol."""
    return {p["symbol"]: float(p["qty"]) for p in raw_client.get_all_positions()}


def get_latest_price(symbol: str, data_client: StockHistoricalDataClient) -> float:
    trade = data_client.get_stock_latest_trade(StockLatestTradeRequest(symbol_or_symbols=symbol))
    return float(trade[symbol].price)


def buy(client: TradingClient, agent: str, account: str, symbol: str, dollars: float, price: float) -> float:
    """Buy about `dollars` worth. Uses fractional shares when allowed, else whole shares.
    Returns the dollars committed (0 if nothing could be bought)."""
    try:
        client.submit_order(MarketOrderRequest(
            symbol=symbol, notional=round(dollars, 2), side=OrderSide.BUY,
            time_in_force=TimeInForce.DAY, client_order_id=new_order_id(agent, "buy", account),
        ))
        return round(dollars, 2)
    except Exception as e:
        if "fractional" not in str(e).lower():
            raise
    shares = math.floor(dollars / price)
    if shares < 1:
        return 0.0
    client.submit_order(MarketOrderRequest(
        symbol=symbol, qty=shares, side=OrderSide.BUY,
        time_in_force=TimeInForce.DAY, client_order_id=new_order_id(agent, "buy", account),
    ))
    return shares * price


def sell(client: TradingClient, agent: str, account: str, symbol: str, qty: float):
    client.submit_order(MarketOrderRequest(
        symbol=symbol, qty=round(qty, 9), side=OrderSide.SELL,
        time_in_force=TimeInForce.DAY, client_order_id=new_order_id(agent, "sell", account),
    ))


def _px(p: float) -> float:
    return round(p, 2 if p >= 1 else 4)


def buy_protected(client: TradingClient, agent: str, account: str, symbol: str, dollars: float,
                  price: float, stop_price: float, target_price: float,
                  allow_unprotected: bool = True) -> tuple[float, bool]:
    """Buy with the stop loss and take profit placed at Alpaca, which watches the price
    every second and sells the moment either is hit (between our 30-minute runs).
    Needs whole shares; when those would leave too much of the money unused (pricey
    stocks), buys fractional shares without protection instead.
    With allow_unprotected=False it uses any whole number of shares, or doesn't buy.
    Returns (dollars committed, protected)."""
    shares = math.floor(dollars / price)
    if not allow_unprotected:
        if shares < 1:
            return 0.0, False
    elif shares < 1 or shares * price < 0.8 * dollars:
        return buy(client, agent, account, symbol, dollars, price), False
    from alpaca.trading.enums import OrderClass
    from alpaca.trading.requests import TakeProfitRequest, StopLossRequest
    client.submit_order(MarketOrderRequest(
        symbol=symbol, qty=shares, side=OrderSide.BUY, time_in_force=TimeInForce.GTC,
        order_class=OrderClass.BRACKET,
        take_profit=TakeProfitRequest(limit_price=_px(target_price)),
        stop_loss=StopLossRequest(stop_price=_px(stop_price)),
        client_order_id=new_order_id(agent, "buy", account),
    ))
    return shares * price, True


def release_legs(raw_client: TradingClient, leg_ids: list[str]) -> bool:
    """Cancel a trade's Alpaca stop/target orders so the bot can sell it itself.
    False if one of them already sold (then the bot must not sell too)."""
    import time
    for leg in leg_ids:
        try:
            raw_client.cancel_order_by_id(leg)
        except Exception:
            pass  # cancelling one leg cancels its partner; or it already filled
    for _ in range(5):
        statuses = [raw_client.get_order_by_id(leg)["status"] for leg in leg_ids]
        if any(s in ("filled", "partially_filled") for s in statuses):
            return False
        if all(s in ("canceled", "expired", "rejected", "replaced") for s in statuses):
            time.sleep(1)  # give Alpaca a moment to free the shares
            return True
        time.sleep(1)
    return False
