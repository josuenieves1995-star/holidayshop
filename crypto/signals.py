"""Hourly price data from Alpaca and the indicators the strategies use."""
from datetime import datetime, timedelta, timezone

import pandas as pd
from alpaca.data.historical import CryptoHistoricalDataClient
from alpaca.data.requests import CryptoBarsRequest
from alpaca.data.timeframe import TimeFrame

from config import ALPACA_API_KEY, ALPACA_SECRET_KEY


def _rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = gain / loss.replace(0, 1e-12)
    return 100 - 100 / (1 + rs)


def indicators(bars: list[dict]) -> dict | None:
    """Latest indicator values from a list of raw hourly bars (oldest first)."""
    if len(bars) < 60:
        return None
    df = pd.DataFrame(bars)
    close, high = df["c"].astype(float), df["h"].astype(float)
    return {
        "close": float(close.iloc[-1]),
        "ema20": float(close.ewm(span=20, adjust=False).mean().iloc[-1]),
        "ema50": float(close.ewm(span=50, adjust=False).mean().iloc[-1]),
        "rsi": float(_rsi(close).iloc[-1]),
        "high24": float(high.iloc[-25:-1].max()),     # the 24 hours before this one
        "ret24": float(close.iloc[-1] / close.iloc[-25] - 1),
    }


def fetch_signals(symbols: list[str]) -> dict[str, dict]:
    """symbol -> indicators, for every symbol with enough history."""
    client = CryptoHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, raw_data=True)
    end = datetime.now(timezone.utc)
    raw = client.get_crypto_bars(CryptoBarsRequest(
        symbol_or_symbols=symbols, timeframe=TimeFrame.Hour, start=end - timedelta(days=6), end=end,
    )) or {}
    out = {}
    for sym, bars in raw.items():
        sig = indicators(sorted(bars, key=lambda b: b["t"]))
        if sig:
            sig["symbol"] = sym
            out[sym] = sig
    return out


def momentum_leaders(sigs: dict[str, dict], n: int = 3, min_ret: float = 0.02) -> list[str]:
    ranked = sorted(sigs.values(), key=lambda s: s["ret24"], reverse=True)
    return [s["symbol"] for s in ranked[:n] if s["ret24"] >= min_ret]
