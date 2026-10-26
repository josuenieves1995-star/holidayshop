"""
Scans Alpaca's universe for liquid stocks between $0.50 and $5.
Returns the top N symbols sorted by volume, descending.
"""
import time

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import GetAssetsRequest
from alpaca.trading.enums import AssetClass, AssetStatus
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockLatestBarRequest

from penny.config import (
    ALPACA_API_KEY, ALPACA_SECRET_KEY, PAPER, MAIN_WATCHLIST,
    MIN_PRICE, MAX_PRICE, MIN_VOLUME, TOP_N_STOCKS,
)


def get_tradeable_symbols(trading_client: TradingClient) -> list[str]:
    req = GetAssetsRequest(asset_class=AssetClass.US_EQUITY, status=AssetStatus.ACTIVE)
    return [
        a.symbol for a in trading_client.get_all_assets(req)
        if a.tradable
        and "." not in a.symbol and "/" not in a.symbol
        and len(a.symbol) <= 5
        and a.symbol not in MAIN_WATCHLIST
    ]


def _batch_latest_bars(symbols, data_client, batch_size: int = 500) -> dict:
    result = {}
    for i in range(0, len(symbols), batch_size):
        try:
            bars = data_client.get_stock_latest_bar(
                StockLatestBarRequest(symbol_or_symbols=symbols[i: i + batch_size])
            )
            result.update(bars)
        except Exception as e:
            print(f"[Scanner] Batch {i // batch_size} failed: {e}")
        time.sleep(0.3)
    return result


def scan_penny_stocks() -> list[str]:
    print("[Scanner] Fetching tradeable symbols...")
    trading_client = TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=PAPER)
    data_client = StockHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY)
    symbols = get_tradeable_symbols(trading_client)
    print(f"[Scanner] {len(symbols)} tradeable symbols. Fetching latest bars...")

    candidates = []
    for sym, bar in _batch_latest_bars(symbols, data_client).items():
        try:
            price, volume = float(bar.close), int(bar.volume)
        except Exception:
            continue
        if MIN_PRICE <= price <= MAX_PRICE and volume >= MIN_VOLUME:
            candidates.append((sym, volume))

    candidates.sort(key=lambda x: x[1], reverse=True)
    top = [sym for sym, _ in candidates[:TOP_N_STOCKS]]
    print(f"[Scanner] {len(candidates)} candidates. Top {len(top)}: {top}")
    return top
