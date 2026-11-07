"""5-minute price data from Alpaca and the indicators the scalping rules use."""
from datetime import datetime, timedelta, timezone

import pandas as pd
from alpaca.data.historical import CryptoHistoricalDataClient
from alpaca.data.requests import CryptoBarsRequest
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

from config import ALPACA_API_KEY, ALPACA_SECRET_KEY


def _rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = gain / loss.replace(0, 1e-12)
    return 100 - 100 / (1 + rs)


def fast_indicators(bars: list[dict]) -> dict | None:
    """Latest values from 5-minute bars (oldest first)."""
    if len(bars) < 30:
        return None
    df = pd.DataFrame(bars)
    close, high = df["c"].astype(float), df["h"].astype(float)
    return {
        "close": float(close.iloc[-1]),
        "ret15": float(close.iloc[-1] / close.iloc[-4] - 1),
        "ema12": float(close.ewm(span=12, adjust=False).mean().iloc[-1]),   # ~1 hour
        "rsi5": float(_rsi(close).iloc[-1]),
        "high60": float(high.iloc[-13:-1].max()),                           # the hour before this bar
    }


def fetch_signals(symbols: list[str]) -> dict[str, dict]:
    """symbol -> {"symbol", "fast": 5-minute indicators}, for every symbol with enough data."""
    client = CryptoHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, raw_data=True)
    end = datetime.now(timezone.utc)
    raw = client.get_crypto_bars(CryptoBarsRequest(
        symbol_or_symbols=symbols, timeframe=TimeFrame(5, TimeFrameUnit.Minute),
        start=end - timedelta(hours=4), end=end,
    )) or {}
    out = {}
    for sym, bars in raw.items():
        fast = fast_indicators(sorted(bars, key=lambda b: b["t"]))
        if fast:
            out[sym] = {"symbol": sym, "fast": fast}
    return out
