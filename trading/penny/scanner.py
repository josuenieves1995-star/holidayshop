"""
Scans Alpaca's universe for liquid stocks between $0.50 and $5.
Returns the top N symbols sorted by volume, descending.
"""
import time
from datetime import datetime, timedelta, timezone

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import GetAssetsRequest
from alpaca.trading.enums import AssetClass, AssetStatus
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame
from alpaca.data.enums import DataFeed

from penny.config import (
    ALPACA_API_KEY, ALPACA_SECRET_KEY, PAPER, MAIN_WATCHLIST,
    MIN_PRICE, MAX_PRICE, MIN_VOLUME, TOP_N_STOCKS,
)


def get_tradeable_symbols() -> list[str]:
    # raw_data: alpaca-py rejects assets on exchanges it doesn't know yet (e.g. TXSE),
    # so read the plain JSON instead of its typed models.
    raw_client = TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=PAPER, raw_data=True)
    req = GetAssetsRequest(asset_class=AssetClass.US_EQUITY, status=AssetStatus.ACTIVE)
    symbols = []
    for a in raw_client.get_all_assets(req):
        sym = a.get("symbol", "")
        if (a.get("tradable") and sym
                and "." not in sym and "/" not in sym
                and len(sym) <= 5
                and sym not in MAIN_WATCHLIST
                and not _is_fund(a.get("name") or "")):
            symbols.append(sym)
    return symbols


# Leveraged/inverse ETFs and other funds show up as "cheap, high volume" but
# lose value over time by design. The penny agent should trade companies.
_FUND_WORDS = (" etf", " etn", " fund", "leveraged", "inverse",
               "2x", "3x", "1.5x", "-1x", "proshares", "direxion")


def _is_fund(name: str) -> bool:
    n = name.lower()
    return any(w in n for w in _FUND_WORDS)


def _fetch_daily_bars(client, symbols, feed) -> dict:
    """Most recent daily bar per symbol as {symbol: (close, volume)}."""
    end = datetime.now(timezone.utc) - timedelta(minutes=20)  # free plan: full-market data must be 15+ min old
    req = StockBarsRequest(
        symbol_or_symbols=symbols, timeframe=TimeFrame.Day,
        start=end - timedelta(days=7), end=end, feed=feed,
    )
    out = {}
    for sym, bars in (client.get_stock_bars(req) or {}).items():
        if bars:
            last = bars[-1]
            out[sym] = (float(last["c"]), int(last["v"]))
    return out


def _batch_daily_bars(symbols, batch_size: int = 200) -> tuple[dict, int]:
    """Daily bars for all symbols, plus the volume threshold that fits the data feed.

    Uses full-market (SIP) volume when the account allows it. Otherwise falls back to
    IEX, which only sees ~2-3% of volume, so the threshold is scaled down to match.
    (The old code used the latest 1-minute bar, so nothing ever passed the volume bar.)
    """
    client = StockHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, raw_data=True)
    feed, min_volume = DataFeed.SIP, MIN_VOLUME
    result = {}
    for i in range(0, len(symbols), batch_size):
        batch = symbols[i: i + batch_size]
        try:
            result.update(_fetch_daily_bars(client, batch, feed))
        except Exception as e:
            if feed == DataFeed.SIP:
                print(f"[Scanner] Full-market data unavailable ({e}); using IEX volume instead.")
                feed, min_volume = DataFeed.IEX, MIN_VOLUME // 40
                try:
                    result.update(_fetch_daily_bars(client, batch, feed))
                except Exception as e2:
                    print(f"[Scanner] Batch {i // batch_size} failed: {e2}")
            else:
                print(f"[Scanner] Batch {i // batch_size} failed: {e}")
        time.sleep(0.3)
    return result, min_volume


def scan_penny_stocks() -> list[str]:
    print("[Scanner] Fetching tradeable symbols...")
    symbols = get_tradeable_symbols()
    print(f"[Scanner] {len(symbols)} tradeable symbols. Fetching daily bars...")

    bars, min_volume = _batch_daily_bars(symbols)
    candidates = []
    for sym, (price, volume) in bars.items():
        if MIN_PRICE <= price <= MAX_PRICE and volume >= min_volume:
            candidates.append((sym, volume))

    candidates.sort(key=lambda x: x[1], reverse=True)
    top = [sym for sym, _ in candidates[:TOP_N_STOCKS]]
    print(f"[Scanner] {len(candidates)} candidates. Top {len(top)}: {top}")
    return top
