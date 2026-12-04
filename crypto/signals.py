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


def trend_indicators(bars: list[dict]) -> dict:
    """The "strength" picture from ~2 days of 5-minute bars (oldest first): how far below its
    24-hour high, hourly RSI, and the slope of the hourly 20-period average over 4 hours.
    The technical-analysis study found these separate winners from losers best."""
    if len(bars) < 288:
        return {}
    df = pd.DataFrame(bars)
    df["t"] = pd.to_datetime(df["t"], utc=True)
    df = df.set_index("t").sort_index()
    close, high = df["c"].astype(float), df["h"].astype(float)
    hourly = close.resample("1h").last().dropna()
    if len(hourly) and hourly.index[-1] + timedelta(hours=1) > df.index[-1] + timedelta(minutes=5):
        hourly = hourly.iloc[:-1]   # the current hour hasn't closed yet
    if len(hourly) < 25:
        return {}
    ema20 = hourly.ewm(span=20, adjust=False).mean()
    return {
        "below_high24": float(close.iloc[-1] / high.iloc[-288:].max() - 1),
        "rsi_1h": float(_rsi(hourly).iloc[-1]),
        "ema20_1h_slope": float(ema20.iloc[-1] / ema20.iloc[-5] - 1),
        "ret24": float(close.iloc[-1] / close.iloc[-288] - 1),
    }


BTC_DROP = -0.01      # a 24-hour BTC move below this counts as a falling market
MARKET = "BTC/USD"   # not traded, but its 24-hour move tells whether the whole market is falling


def btc_moves(bars: list[dict]) -> tuple[float | None, float | None]:
    """BTC's move over the last 24 hours and the last hour, from 5-minute bars, up to the
    latest bar (not just closed hourly bars, so a fast drop shows up within minutes)."""
    if not bars:
        return None, None
    last_t, last = bars[-1]["t"], bars[-1]["c"]

    def move(hours):
        start = (datetime.fromisoformat(str(last_t).replace("Z", "+00:00")) - timedelta(hours=hours))
        past = [b for b in bars if datetime.fromisoformat(str(b["t"]).replace("Z", "+00:00")) <= start]
        return last / past[-1]["c"] - 1 if past else None
    return move(24), move(1)


def btc_last_drop(bars: list[dict], floor: float, within_hours: float = 24) -> float | None:
    """Hours since BTC's 24-hour move was last below `floor` (checked at every 5-minute bar of
    the last `within_hours`), or None if it wasn't. Lets the market filter stay on after a crash
    even when the 24-hour window has rolled past the drop."""
    if not bars:
        return None
    ts = [datetime.fromisoformat(str(b["t"]).replace("Z", "+00:00")) for b in bars]
    now, j, last = ts[-1], 0, None
    for i, t in enumerate(ts):
        if t < now - timedelta(hours=within_hours):
            continue
        while j + 1 < len(ts) and ts[j + 1] <= t - timedelta(hours=24):
            j += 1
        if ts[j] <= t - timedelta(hours=24) and bars[i]["c"] / bars[j]["c"] - 1 < floor:
            last = (now - t).total_seconds() / 3600
    return last


def fetch_signals(symbols: list[str]) -> dict[str, dict]:
    """symbol -> {"symbol", "fast": 5-minute indicators, "trend": strength indicators,
    "btc24": BTC's 24-hour move, "btc1h": its 1-hour move,
    "btc_drop_h": hours since BTC was last down more than 1% in 24h (None if not in the last day)}, for every symbol with enough data."""
    client = CryptoHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, raw_data=True)
    end = datetime.now(timezone.utc)
    raw = client.get_crypto_bars(CryptoBarsRequest(
        symbol_or_symbols=sorted(set(symbols) | {MARKET}), timeframe=TimeFrame(5, TimeFrameUnit.Minute),
        start=end - timedelta(hours=48), end=end,
    )) or {}
    btc_bars = sorted(raw.get(MARKET, []), key=lambda b: b["t"])
    btc, btc1h = btc_moves(btc_bars)
    btc_drop_h = btc_last_drop(btc_bars, BTC_DROP)
    out = {}
    for sym, bars in raw.items():
        if sym not in symbols:
            continue
        bars = sorted(bars, key=lambda b: b["t"])
        fast = fast_indicators(bars[-60:])
        if fast:
            out[sym] = {"symbol": sym, "fast": fast, "trend": trend_indicators(bars), "btc24": btc,
                        "btc1h": btc1h, "btc_drop_h": btc_drop_h}
    return out
