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
    trained_at = datetime.fromisoformat(meta["trained_at"])
    return datetime.now() - trained_at > timedelta(days=RETRAIN_INTERVAL_DAYS)


def has_edge(meta: dict, margin: float = 0.05, min_folds: int = 4) -> bool:
    """True if the model's buy signals clearly and consistently beat guessing 'up'."""
    if not meta:
        return False
    beats_on_average = meta.get("cv_precision_mean", 0) > meta.get("cv_base_rate", 1) + margin
    consistent = meta.get("cv_folds_beating_base", 0) >= min_folds
    return beats_on_average and consistent


def predict(symbol: str, model, scaler) -> tuple[float, bool]:
    """Returns (probability of an up-move, ok)."""
    df = fetch_history(symbol, days=200)
    if df.empty or len(df) < 60:
        return 0.0, False
    df = add_features(df)
    if df.empty:
        return 0.0, False
    latest = scaler.transform(df[FEATURE_COLS].iloc[-1:].values)
    return float(model.predict_proba(latest)[0][1]), True
