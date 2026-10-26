"""
Core trading loop for the main stock agent. Each cycle is self-contained
(everything it needs comes from Alpaca or the state folder), so it can run
from a PC loop or as a one-off cloud job.
"""
import broker
import risk
import model as ml
from config import (
    WATCHLIST, MIN_SIGNAL_CONFIDENCE, REQUIRE_MODEL_EDGE, NO_NEW_ENTRIES_BEFORE_CLOSE_MIN,
)
from logger import log_trade, log_event


def retrain() -> dict:
    log_event("Retraining stock model...")
    meta = ml.train(WATCHLIST)
    if meta:
        log_event(
            f"Retrain complete. Precision {meta['cv_precision_mean']:.3f} "
            f"vs guessing {meta['cv_base_rate']:.3f} -> "
            f"{'has an edge' if ml.has_edge(meta) else 'NO edge (buys paused)'}"
        )
    return meta


def ensure_model():
    meta = ml.load_meta()
    if ml.needs_retrain(meta):
        meta = retrain()
    model, scaler = ml.load_model()
    return model, scaler, meta


def run_cycle():
    """One cycle: check exits on our positions, then look for new entries."""
    client, data_client = broker.get_client(), broker.get_data_client()

    is_open, mins_to_close = broker.market_status(client)
    if not is_open:
        log_event("Market closed - skipping stock cycle.")
        return

    model, scaler, meta = ensure_model()
    if model is None:
        log_event("No model available (training failed) - skipping.")
        return

    acct = broker.get_account(client)
    pv = acct["portfolio_value"]
    log_event(f"Portfolio: ${pv:,.2f} | Cash: ${acct['cash']:,.2f} | "
              f"Today: {-risk.daily_loss_pct(acct):+.2%}")

    if risk.is_daily_loss_limit_hit(acct):
        log_event("Daily loss limit hit - no new trades today.")
        return

    # Only manage the main watchlist; penny positions belong to the penny agent.
    positions = {s: p for s, p in broker.get_positions(client).items() if s in WATCHLIST}

    # --- EXITS ---
    for symbol, pos in positions.items():
        try:
            price = broker.get_latest_price(symbol, data_client)
            entry = float(pos.avg_entry_price)
            qty = float(pos.qty)
            reason = None
            if risk.should_stop_out(price, entry):
                reason = "stop_loss"
            elif risk.should_take_profit(price, entry):
                reason = "take_profit"
            if reason:
                broker.close_position(client, symbol)
                pnl = (price - entry) * qty
                log_trade(symbol, "SELL", qty, price, pnl=pnl, note=reason)
                log_event(f"SELL {symbol} @ ${price:.2f} ({reason}) | P&L: ${pnl:+.2f}")
        except Exception as e:
            log_event(f"Exit check error for {symbol}: {e}")

    positions = {s: p for s, p in broker.get_positions(client).items() if s in WATCHLIST}

    # --- ENTRIES ---
    if mins_to_close < NO_NEW_ENTRIES_BEFORE_CLOSE_MIN:
        log_event("Close to market close - no new entries.")
        return
    if REQUIRE_MODEL_EDGE and not ml.has_edge(meta):
        log_event("Model shows no edge over guessing - not buying. (Set REQUIRE_MODEL_EDGE=False to override.)")
        return
    if not risk.can_open_position(len(positions)):
        log_event(f"Max positions ({len(positions)}) reached - skipping entry scan.")
        return

    pending = broker.open_order_symbols(client)
    signals = []
    for symbol in WATCHLIST:
        if symbol in positions or symbol in pending:
            continue
        try:
            confidence, ok = ml.predict(symbol, model, scaler)
            if ok and confidence >= MIN_SIGNAL_CONFIDENCE:
                signals.append((symbol, confidence))
        except Exception as e:
            log_event(f"Prediction error for {symbol}: {e}")

    if not signals:
        log_event("No buy signals this cycle.")
    signals.sort(key=lambda x: x[1], reverse=True)

    open_count = len(positions)
    for symbol, confidence in signals:
        if not risk.can_open_position(open_count):
            break
        try:
            dollars = min(risk.position_dollars(pv), acct["buying_power"])
            if dollars < 1:
                log_event("Out of buying power.")
                break
            price = broker.get_latest_price(symbol, data_client)
            broker.place_buy_notional(client, symbol, dollars)
            open_count += 1
            acct["buying_power"] -= dollars
            log_trade(symbol, "BUY", dollars / price, price, confidence=confidence)
            log_event(
                f"BUY ${dollars:,.2f} of {symbol} @ ~${price:.2f} | conf={confidence:.0%} "
                f"| SL=${risk.stop_loss_price(price):.2f} TP=${risk.take_profit_price(price):.2f}"
            )
        except Exception as e:
            log_event(f"Buy error for {symbol}: {e}")
