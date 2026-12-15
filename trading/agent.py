"""
Main stock agent: trades the big-stock watchlist across the strategy groups of $100 accounts.
Each cycle is self-contained, so it can run from a PC loop or as a one-off cloud job.
"""
import broker
import journal
import ledger as ledger_mod
import model as ml
import risk
import strategies
from config import WATCHLIST, REQUIRE_MODEL_EDGE, NO_NEW_ENTRIES_BEFORE_CLOSE_MIN, MAX_ACCOUNTS_PER_STOCK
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
    journal.record_auto_exits(book, AGENT)
    prices: dict[str, float] = {}

    def price_of(sym: str) -> float:
        if sym not in prices:
            prices[sym] = broker.get_latest_price(sym, data_client)
        return prices[sym]

    # --- EXITS (each account follows its strategy's rules) ---
    for acct_id, h in list(book.held_by(AGENT).items()):
        acct = book.accounts[acct_id]
        if acct.reserved:
            continue
        strat = strategies.for_account(acct_id)
        ex = strat.exits.get(AGENT, strategies.BASE_MAIN)
        try:
            price = price_of(h.symbol)
            reason = risk.exit_reason(h, price, ex.stop, ex.target, ex.hold_days, mins_to_close=mins_to_close)
            if not reason:
                continue
            if h.protected and reason.startswith(("stop loss", "take profit")):
                continue  # Alpaca's own order sells this one
            if risk.day_trade_blocked(book, h):
                log_event(f"{h.symbol} ({acct_id}): wanted to sell ({reason}) but day-trade limit reached.")
                continue
            qty = min(h.qty, held_in_account.get(h.symbol, 0.0))
            if qty <= 0:
                log_event(f"{h.symbol}: not in the account anymore - skipping.")
                continue
            if h.protected and not broker.release_legs(raw, h.leg_ids):
                log_event(f"{h.symbol} ({acct_id}): couldn't release Alpaca's stop/target orders (or they just sold) - checking next run.")
                continue
            broker.sell(client, AGENT, acct_id, h.symbol, qty)
            held_in_account[h.symbol] = held_in_account.get(h.symbol, 0.0) - qty
            balance = book.note_sell(h, price)
            journal.record_exit(AGENT, acct_id, h.symbol, qty, h.avg_price, price, reason,
                                h.opened_at, balance, strat.name)
        except Exception as e:
            log_event(f"Exit error for {h.symbol} ({acct_id}): {e}")

    # --- ENTRIES ---
    idle = sum(1 for a in book.accounts.values() if not a.busy)
    log_event(f"[Stocks] {len(book.held_by(AGENT))} open | {idle} idle accounts | buy bar {journal.threshold():.0%}")

    if mins_to_close < NO_NEW_ENTRIES_BEFORE_CLOSE_MIN:
        log_event("Close to market close - no new entries.")
        return
    if REQUIRE_MODEL_EDGE and not ml.has_edge(meta):
        log_event("Model shows no edge over guessing - not buying.")
        return

    bar = journal.threshold()
    signals = []
    for symbol in WATCHLIST:
        try:
            prob, features = ml.predict(symbol, model, scaler)
            if features and prob >= bar:
                signals.append((symbol, prob, features))
        except Exception as e:
            log_event(f"Prediction error for {symbol}: {e}")

    if not signals:
        log_event(f"No stock signals above {bar:.0%} this cycle.")
    signals.sort(key=lambda x: x[1], reverse=True)

    # Each signal is offered to every strategy group that accepts it, so the groups'
    # results compare their rules on the same trades.
    now_mins = strategies.et_minutes()
    capped = set()
    for symbol, prob, features in signals:
        info = {"rsi": features.get("rsi"), "d5": features.get("return_5d"), "mins": now_mins,
                **broker.intraday_snapshot(symbol, data_client)}
        for strat in strategies.STRATEGIES:
            if not strat.accepts(AGENT, info):
                continue
            ex = strat.exits[AGENT]
            if ex.hold_days == 0 and mins_to_close < 60:
                continue  # too late in the day to start a same-day trade
            if symbol in book.symbols_in(strat.accounts):
                continue
            if book.holders_of(symbol) >= MAX_ACCOUNTS_PER_STOCK:
                capped.add(symbol)
                continue   # spread the risk: later groups try the next-best signal instead
            acct = book.idle_account(strat.accounts, AGENT, strat.cap(AGENT))
            if acct is None:
                continue
            dollars = risk.trade_dollars(acct)
            try:
                price = price_of(symbol)
                spent, protected = broker.buy_protected(client, AGENT, acct.id, symbol, dollars, price,
                                                        price * (1 - ex.stop), price * (1 + ex.target),
                                                        allow_unprotected=not strat.protected_only)
                if spent <= 0:
                    continue
                balance_before = acct.cash
                book.note_buy(acct, AGENT, symbol, spent)
                reasons = [f"model gives {prob:.0%} odds of a 1%+ rise within 3 days (bar {bar:.0%})"] + ml.explain(features)
                if protected:
                    reasons.append("stop loss and take profit are placed at Alpaca, which sells within seconds of either")
                journal.record_entry(AGENT, acct.id, symbol, spent, price, prob, reasons,
                                     price * (1 - ex.stop), price * (1 + ex.target), ex.hold_days,
                                     balance_before, strat.name)
            except Exception as e:
                log_event(f"Buy error for {symbol} ({acct.id}): {e}")
    if capped:
        log_event(f"Account cap: {', '.join(sorted(capped))} already held by {MAX_ACCOUNTS_PER_STOCK} accounts - no more buys of it.")
