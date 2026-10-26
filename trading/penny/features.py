"""
Feature extraction for penny stocks.
Training and live trading both use `state_at`, so the model sees the
same kind of input in both. (Before, live trading used different
calculations than training, which made the model's decisions meaningless.)
"""
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import ta
import yfinance as yf

from penny.config import STATE_DIM


def fetch(symbol: str, days: int = 60) -> pd.DataFrame:
    end = datetime.now()
    start = end - timedelta(days=days)
    df = yf.download(symbol, start=start, end=end, progress=False, auto_adjust=True)
    if df.empty:
        return df
    df.columns = [c[0].lower() if isinstance(c, tuple) else c.lower() for c in df.columns]
    return df.dropna().reset_index(drop=True)


def state_at(df: pd.DataFrame, idx: int) -> np.ndarray:
    """State vector for row `idx`, using only the 21 rows up to and including it."""
    window = df.iloc[max(0, idx - 20): idx + 1]
    if len(window) < 15:
        return np.zeros(STATE_DIM, dtype=np.float32)

    close, high, low, volume = window["close"], window["high"], window["low"], window["volume"]
    n = len(close)
    eps = 1e-9
    try:
        vec = np.array([
            ta.momentum.rsi(close, window=min(14, n)).iloc[-1] / 100,
            ta.momentum.roc(close, window=min(5, n - 1)).iloc[-1] / 100,
            ta.momentum.roc(close, window=min(10, n - 1)).iloc[-1] / 100,
            ta.trend.macd(close, window_slow=min(26, n), window_fast=min(12, n - 2)).iloc[-1]
            / (close.iloc[-1] + eps),
            ta.trend.adx(high, low, close, window=min(14, n // 2)).iloc[-1] / 100,
            ta.volatility.bollinger_pband(close).iloc[-1],
            ta.volatility.average_true_range(high, low, close, window=min(14, n - 1)).iloc[-1] / (close.iloc[-1] + eps),
            ta.volume.chaikin_money_flow(high, low, close, volume, window=min(20, n)).iloc[-1],
            # OBV trend over the window, scaled by average volume (comparable across stocks)
            (ta.volume.on_balance_volume(close, volume).iloc[-1]
             - ta.volume.on_balance_volume(close, volume).iloc[0]) / (volume.mean() * n + eps),
            close.iloc[-1] / (ta.trend.ema_indicator(close, window=9).iloc[-1] + eps) - 1,
            close.iloc[-1] / (ta.trend.ema_indicator(close, window=min(21, n)).iloc[-1] + eps) - 1,
            volume.iloc[-1] / (volume.mean() + eps),
            close.pct_change(1).iloc[-1],
            close.pct_change(3).iloc[-1],
            close.pct_change(5).iloc[-1],
            (high.iloc[-1] - low.iloc[-1]) / (close.iloc[-1] + eps),
            close.iloc[-1] / (high.max() + eps) - 1,
            close.iloc[-1] / (low.min() + eps) - 1,
        ], dtype=np.float32)
        return np.clip(np.nan_to_num(vec, nan=0.0, posinf=5.0, neginf=-5.0), -5.0, 5.0)
    except Exception:
        return np.zeros(STATE_DIM, dtype=np.float32)


def all_states(df: pd.DataFrame) -> np.ndarray:
    """Precompute a state for every row (much faster training than recomputing per step)."""
    return np.stack([state_at(df, i) for i in range(len(df))])


def explain(state: np.ndarray) -> list[str]:
    """Plain-English summary of a state vector (see state_at for the order)."""
    rsi = state[0] * 100
    rsi_note = "oversold" if rsi < 30 else "overbought" if rsi > 70 else "neutral"
    return [
        f"RSI {rsi:.0f} ({rsi_note})",
        f"5-day move {state[14]:+.1%}",
        f"volume {state[11]:.1f}x its 20-day average",
        f"{abs(state[16]):.1%} below its 20-day high",
    ]


def extract_state(symbol: str) -> np.ndarray | None:
    """Latest state for a symbol, or None if there isn't enough data."""
    df = fetch(symbol)
    if df.empty or len(df) < 20:
        return None
    return state_at(df, len(df) - 1)
