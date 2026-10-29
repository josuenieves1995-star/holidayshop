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


def buy_bracket(client: TradingClient, agent: str, account: str, symbol: str, qty: int,
                take_profit: float, stop_loss: float):
    """Buy whole shares with an attached take-profit and stop-loss: Alpaca sells
    automatically within seconds of either price being hit, between our runs."""
    from alpaca.trading.enums import OrderClass
    from alpaca.trading.requests import TakeProfitRequest, StopLossRequest
    client.submit_order(MarketOrderRequest(
        symbol=symbol, qty=qty, side=OrderSide.BUY, time_in_force=TimeInForce.DAY,
        order_class=OrderClass.BRACKET,
        take_profit=TakeProfitRequest(limit_price=round(take_profit, 2 if take_profit >= 1 else 4)),
        stop_loss=StopLossRequest(stop_price=round(stop_loss, 2 if stop_loss >= 1 else 4)),
        client_order_id=new_order_id(agent, "buy", account),
    ))


def cancel(client: TradingClient, order_id: str):
    client.cancel_order_by_id(order_id)
