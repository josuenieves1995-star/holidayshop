import os
from datetime import datetime, timedelta

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.model_selection import TimeSeriesSplit
from sklearn.metrics import precision_score

from data import fetch_history, add_features, make_labels, FEATURE_COLS
from config import WATCHLIST, LOOKBACK_DAYS, STATE_DIR, RETRAIN_INTERVAL_DAYS, MIN_SIGNAL_CONFIDENCE

MODEL_PATH = os.path.join(STATE_DIR, "model.joblib")
SCALER_PATH = os.path.join(STATE_DIR, "scaler.joblib")
META_PATH = os.path.join(STATE_DIR, "model_meta.joblib")


def train(symbols: list = WATCHLIST) -> dict:
    print(f"[{datetime.now():%H:%M:%S}] Training model on {len(symbols)} symbols...")
    frames = []
    for sym in symbols:
        df = fetch_history(sym, days=LOOKBACK_DAYS)
        if df.empty or len(df) < 100:
            continue
        df = make_labels(add_features(df))
        df["symbol"] = sym
        frames.append(df)

    if not frames:
        print("No data fetched - check internet connection.")
        return {}

    # Sort by date so cross-validation always tests on days *after* the training days.
    # (Before, rows were grouped by stock, so the test folds leaked future data.)
    all_data = pd.concat(frames).dropna(subset=FEATURE_COLS + ["label"]).sort_index(kind="stable")
    X = all_data[FEATURE_COLS].values
    y = all_data["label"].values

    def new_model():
        return GradientBoostingClassifier(
            n_estimators=200, learning_rate=0.05, max_depth=3,
            subsample=0.8, random_state=42,
        )

    # Measure precision the way we trade: only count predictions above our confidence bar.
    cv_precisions, cv_base_rates = [], []
    for train_idx, val_idx in TimeSeriesSplit(n_splits=5).split(X):
        scaler = StandardScaler().fit(X[train_idx])
        m = new_model().fit(scaler.transform(X[train_idx]), y[train_idx])
        probs = m.predict_proba(scaler.transform(X[val_idx]))[:, 1]
        preds = (probs >= MIN_SIGNAL_CONFIDENCE).astype(int)
        if preds.sum() > 0:
            cv_precisions.append(precision_score(y[val_idx], preds, zero_division=0))
            cv_base_rates.append(float(y[val_idx].mean()))

    scaler = StandardScaler().fit(X)
    model = new_model().fit(scaler.transform(X), y)

    meta = {
        "trained_at": datetime.now().isoformat(),
        "cv_precision_mean": float(np.mean(cv_precisions)) if cv_precisions else 0.0,
        "cv_precision_std": float(np.std(cv_precisions)) if cv_precisions else 0.0,
        "cv_base_rate": float(np.mean(cv_base_rates)) if cv_base_rates else float(y.mean()),
        "cv_folds_scored": len(cv_precisions),
        "cv_folds_beating_base": int(sum(p > b for p, b in zip(cv_precisions, cv_base_rates))),
        "n_samples": int(len(y)),
        "positive_rate": float(y.mean()),
        "symbols": list(symbols),
    }

    joblib.dump(model, MODEL_PATH)
    joblib.dump(scaler, SCALER_PATH)
    joblib.dump(meta, META_PATH)

    print(f"  CV precision at {MIN_SIGNAL_CONFIDENCE:.0%}+ confidence: "
          f"{meta['cv_precision_mean']:.3f} +/- {meta['cv_precision_std']:.3f} "
          f"(guessing would score {meta['cv_base_rate']:.3f})")
    print(f"  Trained on {meta['n_samples']} samples, {meta['positive_rate']:.1%} up-moves")
    return meta


def load_model():
    if not (os.path.exists(MODEL_PATH) and os.path.exists(SCALER_PATH)):
        return None, None
    return joblib.load(MODEL_PATH), joblib.load(SCALER_PATH)


def load_meta() -> dict:
    return joblib.load(META_PATH) if os.path.exists(META_PATH) else {}


def needs_retrain(meta: dict) -> bool:
    if not meta or not os.path.exists(MODEL_PATH):
        return True
    if sorted(meta.get("symbols", [])) != sorted(WATCHLIST):  # watchlist changed
        return True
    trained_at = datetime.fromisoformat(meta["trained_at"])
    return datetime.now() - trained_at > timedelta(days=RETRAIN_INTERVAL_DAYS)


def has_edge(meta: dict, margin: float = 0.05, min_folds: int = 4) -> bool:
    """True if the model's buy signals clearly and consistently beat guessing 'up'."""
    if not meta:
        return False
    beats_on_average = meta.get("cv_precision_mean", 0) > meta.get("cv_base_rate", 1) + margin
    consistent = meta.get("cv_folds_beating_base", 0) >= min_folds
    return beats_on_average and consistent


def predict(symbol: str, model, scaler) -> tuple[float, dict | None]:
    """Returns (probability of a >1% rise within 3 days, latest indicator values) or (0, None)."""
    df = fetch_history(symbol, days=200)
    if df.empty or len(df) < 60:
        return 0.0, None
    df = add_features(df)
    if df.empty:
        return 0.0, None
    row = df[FEATURE_COLS].iloc[-1]
    prob = float(model.predict_proba(scaler.transform(row.values.reshape(1, -1)))[0][1])
    return prob, row.to_dict()


def explain(features: dict) -> list[str]:
    """Plain-English summary of the indicators behind a signal."""
    f = features
    rsi = f["rsi"]
    rsi_note = "oversold" if rsi < 30 else "overbought" if rsi > 70 else "neutral"
    trend = "above" if f["close_ema21_ratio"] >= 1 else "below"
    return [
        f"RSI {rsi:.0f} ({rsi_note})",
        f"price {abs(f['close_ema21_ratio'] - 1):.1%} {trend} its 21-day average",
        f"5-day move {f['return_5d']:+.1%}",
        f"volume {f['vol_ratio']:.1f}x normal",
    ]
