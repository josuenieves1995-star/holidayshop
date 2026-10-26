import pandas as pd
import yfinance as yf
import ta
from datetime import datetime, timedelta
from config import LOOKBACK_DAYS


def fetch_history(symbol: str, days: int = LOOKBACK_DAYS) -> pd.DataFrame:
    end = datetime.now()
    start = end - timedelta(days=days)
    df = yf.download(symbol, start=start, end=end, progress=False, auto_adjust=True)
    if df.empty:
        return df
    df.columns = [c[0].lower() if isinstance(c, tuple) else c.lower() for c in df.columns]
    return df.dropna()


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    close, high, low, volume = df["close"], df["high"], df["low"], df["volume"]
    df["ema_9"] = ta.trend.ema_indicator(close, window=9)
    df["ema_21"] = ta.trend.ema_indicator(close, window=21)
    df["ema_50"] = ta.trend.ema_indicator(close, window=50)
    df["macd"] = ta.trend.macd_diff(close) / close
    df["adx"] = ta.trend.adx(high, low, close)
    df["rsi"] = ta.momentum.rsi(close, window=14)
    df["stoch_k"] = ta.momentum.stoch(high, low, close)
    df["roc"] = ta.momentum.roc(close, window=10)
    df["bb_pct"] = ta.volatility.bollinger_pband(close)
    df["atr_pct"] = ta.volatility.average_true_range(high, low, close) / close
    df["cmf"] = ta.volume.chaikin_money_flow(high, low, close, volume)
    df["vol_ratio"] = volume / volume.rolling(20).mean()
    df["close_ema9_ratio"] = close / df["ema_9"]
    df["close_ema21_ratio"] = close / df["ema_21"]
    df["close_ema50_ratio"] = close / df["ema_50"]
    df["ema9_ema21_ratio"] = df["ema_9"] / df["ema_21"]
    df["return_1d"] = close.pct_change(1)
    df["return_5d"] = close.pct_change(5)
    df["return_10d"] = close.pct_change(10)
    return df.dropna()


def make_labels(df: pd.DataFrame, forward_days: int = 3, threshold: float = 0.01) -> pd.DataFrame:
    """Label 1 if price is up more than `threshold` after `forward_days`."""
    df = df.copy()
    future_return = df["close"].shift(-forward_days) / df["close"] - 1
    # The last rows have no future yet — drop them instead of labelling them 0.
    df = df[future_return.notna()]
    df["label"] = (future_return[future_return.notna()] > threshold).astype(int)
    return df


# Price-scale-free features only, so one model works across $40 and $600 stocks.
FEATURE_COLS = [
    "macd", "adx", "rsi", "stoch_k", "roc", "bb_pct", "atr_pct", "cmf", "vol_ratio",
    "close_ema9_ratio", "close_ema21_ratio", "close_ema50_ratio", "ema9_ema21_ratio",
    "return_1d", "return_5d", "return_10d",
]
