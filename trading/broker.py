from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest, GetOrdersRequest
from alpaca.trading.enums import OrderSide, TimeInForce, QueryOrderStatus
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockLatestTradeRequest
from config import ALPACA_API_KEY, ALPACA_SECRET_KEY, PAPER


def get_client() -> TradingClient:
    return TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=PAPER)


def get_data_client() -> StockHistoricalDataClient:
    return StockHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY)


def get_account(client: TradingClient) -> dict:
    a = client.get_account()
    return {
        "equity": float(a.equity),
        "last_equity": float(a.last_equity),  # equity at yesterday's close
        "cash": float(a.cash),
        "buying_power": float(a.buying_power),
        "portfolio_value": float(a.portfolio_value),
    }


def market_status(client: TradingClient) -> tuple[bool, float]:
    """(is_open, minutes_until_close) from Alpaca's clock — no time zone guessing."""
    c = client.get_clock()
    mins_to_close = (c.next_close - c.timestamp).total_seconds() / 60
    return bool(c.is_open), mins_to_close


def get_positions(client: TradingClient) -> dict:
    return {p.symbol: p for p in client.get_all_positions()}


def open_order_symbols(client: TradingClient) -> set[str]:
    orders = client.get_orders(GetOrdersRequest(status=QueryOrderStatus.OPEN))
    return {o.symbol for o in orders}


def get_latest_price(symbol: str, data_client: StockHistoricalDataClient) -> float:
    trade = data_client.get_stock_latest_trade(StockLatestTradeRequest(symbol_or_symbols=symbol))
    return float(trade[symbol].price)


def place_buy_notional(client: TradingClient, symbol: str, dollars: float):
    """Buy a dollar amount (fractional shares allowed)."""
    order = MarketOrderRequest(
        symbol=symbol,
        notional=round(dollars, 2),
        side=OrderSide.BUY,
        time_in_force=TimeInForce.DAY,
    )
    return client.submit_order(order)


def place_buy_qty(client: TradingClient, symbol: str, qty: int):
    order = MarketOrderRequest(
        symbol=symbol, qty=qty, side=OrderSide.BUY, time_in_force=TimeInForce.DAY,
    )
    return client.submit_order(order)


def close_position(client: TradingClient, symbol: str):
    return client.close_position(symbol)
