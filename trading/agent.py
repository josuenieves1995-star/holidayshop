"""
Main stock agent: trades the big-stock watchlist with part of the shared budget pool.
Each cycle is self-contained, so it can run from a PC loop or as a one-off cloud job.
"""
import broker
import journal
import ledger as ledger_mod
import model as ml
import risk
from config import (
    WATCHLIST, REQUIRE_MODEL_EDGE, NO_NEW_ENTRIES_BEFORE_CLOSE_MIN, MAIN_MAX_POSITIONS,
    STOP_LOSS_PCT, TAKE_PROFIT_PCT, MAX_HOLD_DAYS,
)
from logger import log_event

AGENT = "main"


def retrain() -> dict:
    log_event("Retraining stock model...")
    meta = ml.train(WATCHLIST)
    if meta:
        log_event(
            f"Retrain complete. Precision {meta['cv_precision_mean']:.3f} "
            f"vs guessing {meta['cv_base_rate']:.3f} "
            f"({'has an edge' if ml.has_edge(meta) else 'no clear edge yet'})"
        )
    return meta


def ensure_model():
    meta = ml.load_meta()
    if ml.needs_retrain(meta):
        meta = retrain()
    model, scaler = ml.load_model()
    return model, scaler, meta


def run_cycle():
    client, raw, data_client = broker.get_client(), broker.get_raw_client(), broker.get_data_client()

    is_open, mins_to_close = broker.market_status(client)
    if not is_open:
        log_event("Market closed - skipping stock cycle.")
        return

    model, scaler, meta = ensure_model()
    if model is None:
        log_event("No model available (training failed) - skipping.")
        return

    book = ledger_mod.load(raw)
    held_in_account = broker.account_qty(raw)
    mine = book.held_by(AGENT)

    # --- EXITS ---
    for symbol, h in mine.items():
        try:
            price = broker.get_latest_price(symbol, data_client)
            reason = risk.exit_reason(h, price, STOP_LOSS_PCT, TAKE_PROFIT_PCT, MAX_HOLD_DAYS)
            if not reason or symbol in book.pending:
                continue
            if risk.day_trade_blocked(book, h):
                log_event(f"{symbol} ({h.account}): wanted to sell ({reason}) but would exceed "
                          f"3 day trades in 5 days - holding.")
                continue
            qty = min(h.qty, held_in_account.get(symbol, 0.0))
            if qty <= 0:
                log_event(f"{symbol}: not in the account anymore - skipping.")
                continue
            broker.sell(client, AGENT, h.account, symbol, qty)
            balance = book.note_sell(h, price)
            journal.record_exit(AGENT, h.account, symbol, qty, h.avg_price, price, reason,
                                h.opened_at, balance)
        except Exception as e:
            log_event(f"Exit error for {symbol}: {e}")

    # --- ENTRIES ---
    open_count = len(book.held_by(AGENT))
    idle = sum(1 for a in book.accounts.values() if not a.busy)
    log_event(f"[Stocks] {open_count} open | {idle} idle accounts | buy bar {journal.threshold():.0%}")

    if mins_to_close < NO_NEW_ENTRIES_BEFORE_CLOSE_MIN:
        log_event("Close to market close - no new entries.")
        return
    if REQUIRE_MODEL_EDGE and not ml.has_edge(meta):
        log_event("Model shows no edge over guessing - not buying.")
        return
    if open_count >= MAIN_MAX_POSITIONS:
        log_event(f"Max stock positions ({open_count}) reached.")
        return

    bar = journal.threshold()
    signals = []
    for symbol in WATCHLIST:
        if symbol in book.holdings or symbol in book.pending:
            continue
        try:
            prob, features = ml.predict(symbol, model, scaler)
            if features and prob >= bar:
                signals.append((symbol, prob, features))
        except Exception as e:
            log_event(f"Prediction error for {symbol}: {e}")

    if not signals:
        log_event(f"No stock signals above {bar:.0%} this cycle.")
    signals.sort(key=lambda x: x[1], reverse=True)

    for symbol, prob, features in signals:
        if open_count >= MAIN_MAX_POSITIONS:
            break
        acct = book.free_account()
        if acct is None:
            log_event("Every account is busy or out of money - no new stock trades.")
            break
        dollars = risk.trade_dollars(acct)
        try:
            price = broker.get_latest_price(symbol, data_client)
            spent = broker.buy(client, AGENT, acct.id, symbol, dollars, price)
            if spent <= 0:
                continue
            book.note_buy(acct, AGENT, symbol, spent)
            open_count += 1
            reasons = [f"model gives {prob:.0%} odds of a 1%+ rise within 3 days (bar {bar:.0%})"] + ml.explain(features)
            journal.record_entry(AGENT, acct.id, symbol, spent, price, prob, reasons,
                                 price * (1 - STOP_LOSS_PCT), price * (1 + TAKE_PROFIT_PCT), MAX_HOLD_DAYS,
                                 acct.cash + spent)
        except Exception as e:
            log_event(f"Buy error for {symbol}: {e}")
