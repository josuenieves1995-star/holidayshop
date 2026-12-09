"""
Trading loop for penny stocks using the DQN agent, across the strategy groups of $100 accounts.
"""
import torch

import broker
import journal
import ledger as ledger_mod
import risk
import strategies
from penny.config import MAX_PRICE, NEAR_BUY, NO_NEW_ENTRIES_BEFORE_CLOSE_MIN, PAUSED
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
    prices: dict[str, float] = {}
    states: dict = {}

    def price_of(sym: str) -> float:
        if sym not in prices:
            prices[sym] = broker.get_latest_price(sym, dc)
        return prices[sym]

    def state_of(sym: str):
        if sym not in states:
            states[sym] = extract_state(sym)
        return states[sym]

    def learn_from_auto_exit(t, change):
        nonlocal learned
        state = state_of(t.symbol)
        if state is not None:
            agent.remember(state, 2, change * 100, state, True)
            agent.learn()
            learned = True

    journal.record_auto_exits(book, AGENT, learn_from_auto_exit)

    # --- EXITS (each account follows its strategy's rules) ---
    for acct_id, h in list(book.held_by(AGENT).items()):
        acct = book.accounts[acct_id]
        if acct.reserved:
            continue
        strat = strategies.for_account(acct_id)
        ex = strat.exits.get(AGENT, strategies.BASE_PENNY)
        try:
            price = price_of(h.symbol)
            state = state_of(h.symbol)
            rl_sell = strat.rl_sell and state is not None and agent.act(state, training=False) == 2
            reason = risk.exit_reason(h, price, ex.stop, ex.target, ex.hold_days, rl_sell, mins_to_close)
            if not reason:
                continue
            if h.protected and reason.startswith(("stop loss", "take profit")):
                continue  # Alpaca's own order sells this one
            if risk.day_trade_blocked(book, h):
                log_event(f"[Penny] {h.symbol} ({acct_id}): wanted to sell ({reason}) but day-trade limit reached.")
                continue
            qty = min(h.qty, held_in_account.get(h.symbol, 0.0))
            if qty <= 0:
                log_event(f"[Penny] {h.symbol}: not in the account anymore - skipping.")
                continue

            if h.protected and not broker.release_legs(raw, h.leg_ids):
                log_event(f"[Penny] {h.symbol} ({acct_id}): couldn't release Alpaca's stop/target orders (or they just sold) - checking next run.")
                continue
            broker.sell(client, AGENT, acct_id, h.symbol, qty)
            held_in_account[h.symbol] = held_in_account.get(h.symbol, 0.0) - qty
            balance = book.note_sell(h, price)

            # Feed the real result back to the RL agent.
            if state is not None:
                agent.remember(state, 2, (price / h.avg_price - 1) * 100, state, True)
                agent.learn()
                learned = True
            journal.record_exit(AGENT, acct_id, h.symbol, qty, h.avg_price, price, reason,
                                h.opened_at, balance, strat.name)
        except Exception as e:
            log_event(f"[Penny] Exit error {h.symbol} ({acct_id}): {e}")

    if learned:
        agent.save()

    # --- ENTRIES ---
    if PAUSED:
        log_event("[Penny] New buys paused (penny bot has lost under every setting) - open trades still managed.")
        return
    if mins_to_close < NO_NEW_ENTRIES_BEFORE_CLOSE_MIN:
        return

    candidates = []
    for sym in watchlist:
        state = state_of(sym)
        if state is None:
            continue
        q = _q_values(agent, state)
        # BUY is the model's top choice, or within NEAR_BUY of it (Dec 2: the model picked no
        # buys for days, so every penny account sat idle; near-buys are labelled and compared).
        if q.argmax() == 1 or q[1] >= max(q[0], q[2]) - NEAR_BUY:
            candidates.append((sym, state, q))

    if not candidates:
        log_event("[Penny] No buy signals this cycle.")
    candidates.sort(key=lambda c: c[2][1] - max(c[2][0], c[2][2]), reverse=True)

    # Each signal is offered to every strategy group that trades penny stocks.
    now_mins = strategies.et_minutes()
    for sym, state, q in candidates:
        info = {"rsi": float(state[0]) * 100, "d5": float(state[14]),
                "qmargin": float(q[1] - max(q[0], q[2])), "mins": now_mins}
        for strat in strategies.STRATEGIES:
            if not strat.accepts(AGENT, info):
                continue
            ex = strat.exits[AGENT]
            if ex.hold_days == 0 and mins_to_close < 60:
                continue  # too late in the day to start a same-day trade
            if sym in book.symbols_in(strat.accounts):
                continue
            acct = book.idle_account(strat.accounts, AGENT, strat.cap(AGENT))
            if acct is None:
                continue
            dollars = risk.trade_dollars(acct)
            try:
                price = price_of(sym)
                if price > MAX_PRICE:
                    break
                spent, protected = broker.buy_protected(client, AGENT, acct.id, sym, dollars, price,
                                                        price * (1 - ex.stop), price * (1 + ex.target),
                                                        allow_unprotected=not strat.protected_only)
                if spent <= 0:
                    continue
                balance_before = acct.cash
                book.note_buy(acct, AGENT, sym, spent)
                margin = float(q[1] - max(q[0], q[2]))
                pick = "prefers BUY" if margin > 0 else f"nearly picks BUY ({-margin:.3f} below its top choice)"
                reasons = [f"RL model {pick} (score {q[1]:.2f} vs hold {q[0]:.2f} / sell {q[2]:.2f})"] + explain(state)
                if protected:
                    reasons.append("stop loss and take profit are placed at Alpaca, which sells within seconds of either")
                journal.record_entry(AGENT, acct.id, sym, spent, price, margin, reasons,
                                     price * (1 - ex.stop), price * (1 + ex.target), ex.hold_days,
                                     balance_before, strat.name)
            except Exception as e:
                log_event(f"[Penny] Buy error {sym} ({acct.id}): {e}")
