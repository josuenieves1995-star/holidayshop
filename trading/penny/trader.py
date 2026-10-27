"""
Trading loop for penny stocks using the DQN agent, sharing the budget pool with the main agent.
"""
import torch

import broker
import journal
import ledger as ledger_mod
import risk
from penny.config import (
    MAX_PRICE, MAX_OPEN_POSITIONS, STOP_LOSS_PCT, TAKE_PROFIT_PCT, MAX_HOLD_DAYS,
    NO_NEW_ENTRIES_BEFORE_CLOSE_MIN,
)
from penny.rl_model import DQNAgent
from penny.features import extract_state, explain
from penny.logger import log_event

AGENT = "penny"


def _q_values(agent: DQNAgent, state):
    with torch.no_grad():
        t = torch.FloatTensor(state).unsqueeze(0).to(agent.device)
        return agent.policy_net(t)[0].cpu().numpy()


def run_cycle(agent: DQNAgent, watchlist: list[str]):
    client, raw, dc = broker.get_client(), broker.get_raw_client(), broker.get_data_client()
    is_open, mins_to_close = broker.market_status(client)
    if not is_open:
        log_event("[Penny] Market closed - skipping cycle.")
        return

    book = ledger_mod.load(raw)
    held_in_account = broker.account_qty(raw)
    learned = False

    # --- EXITS ---
    for sym, h in book.held_by(AGENT).items():
        try:
            if sym in book.pending:
                continue
            price = broker.get_latest_price(sym, dc)
            state = extract_state(sym)
            rl_sell = state is not None and agent.act(state, training=False) == 2
            reason = risk.exit_reason(h, price, STOP_LOSS_PCT, TAKE_PROFIT_PCT, MAX_HOLD_DAYS, rl_sell)
            if not reason:
                continue
            if risk.day_trade_blocked(book, h):
                log_event(f"[Penny] {sym}: wanted to sell ({reason}) but would exceed 3 day trades in 5 days.")
                continue
            qty = min(h.qty, held_in_account.get(sym, 0.0))
            if qty <= 0:
                log_event(f"[Penny] {sym}: not in the account anymore - skipping.")
                continue

            broker.sell(client, AGENT, sym, qty)
            if ledger_mod.opened_today(h):
                book.day_trades_5d += 1
            book.cash += qty * price
            del book.holdings[sym]

            # Feed the real result back to the RL agent.
            if state is not None:
                agent.remember(state, 2, (price / h.avg_price - 1) * 100, state, True)
                agent.learn()
                learned = True
            prices = {s: hh.avg_price for s, hh in book.holdings.items()}
            journal.record_exit(AGENT, sym, qty, h.avg_price, price, reason, h.opened_at, book.equity(prices))
        except Exception as e:
            log_event(f"[Penny] Exit error {sym}: {e}")

    if learned:
        agent.save()

    # --- ENTRIES ---
    open_count = len(book.held_by(AGENT))
    equity = book.equity({})
    if mins_to_close < NO_NEW_ENTRIES_BEFORE_CLOSE_MIN or open_count >= MAX_OPEN_POSITIONS:
        return

    candidates = []
    for sym in watchlist:
        if sym in book.holdings or sym in book.pending:
            continue
        state = extract_state(sym)
        if state is None:
            continue
        q = _q_values(agent, state)
        if q.argmax() == 1:  # BUY
            candidates.append((sym, state, q))

    if not candidates:
        log_event("[Penny] No buy signals this cycle.")
    candidates.sort(key=lambda c: c[2][1] - max(c[2][0], c[2][2]), reverse=True)

    for sym, state, q in candidates:
        if open_count >= MAX_OPEN_POSITIONS:
            break
        dollars = risk.trade_dollars(book, equity)
        if dollars <= 0:
            log_event("[Penny] No budget left for new trades.")
            break
        try:
            price = broker.get_latest_price(sym, dc)
            if price > MAX_PRICE:
                continue
            spent = broker.buy(client, AGENT, sym, dollars, price)
            if spent <= 0:
                continue
            book.cash -= spent
            open_count += 1
            margin = float(q[1] - max(q[0], q[2]))
            reasons = [f"RL model prefers BUY (score {q[1]:.2f} vs hold {q[0]:.2f} / sell {q[2]:.2f})"] + explain(state)
            journal.record_entry(AGENT, sym, spent, price, margin, reasons,
                                 price * (1 - STOP_LOSS_PCT), price * (1 + TAKE_PROFIT_PCT), MAX_HOLD_DAYS)
        except Exception as e:
            log_event(f"[Penny] Buy error {sym}: {e}")
