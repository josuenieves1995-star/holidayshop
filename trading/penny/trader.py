"""
Trading loop for penny stocks using the trained DQN agent.
Stateless between runs: entry prices and the daily loss baseline come from Alpaca.
"""
import math

import torch
from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest, GetOrdersRequest
from alpaca.trading.enums import OrderSide, TimeInForce, QueryOrderStatus
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockLatestTradeRequest

from penny.config import (
    ALPACA_API_KEY, ALPACA_SECRET_KEY, PAPER, MAIN_WATCHLIST, MAX_PRICE,
    MAX_POSITION_PCT, MAX_OPEN_POSITIONS, STOP_LOSS_PCT, TAKE_PROFIT_PCT,
    MAX_DAILY_LOSS_PCT, NO_NEW_ENTRIES_BEFORE_CLOSE_MIN,
)
from penny.rl_model import DQNAgent
from penny.features import extract_state
from penny.logger import log_trade, log_event


def _clients():
    return (TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=PAPER),
            StockHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY))


def _price(dc: StockHistoricalDataClient, symbol: str) -> float:
    t = dc.get_stock_latest_trade(StockLatestTradeRequest(symbol_or_symbols=symbol))
    return float(t[symbol].price)


def penny_positions(client: TradingClient) -> dict:
    """Positions this agent owns: anything outside the main watchlist bought under ~$5."""
    return {
        p.symbol: p for p in client.get_all_positions()
        if p.symbol not in MAIN_WATCHLIST and float(p.avg_entry_price) <= MAX_PRICE
    }


def run_cycle(agent: DQNAgent, watchlist: list[str]):
    c, dc = _clients()
    clock = c.get_clock()
    if not clock.is_open:
        log_event("[Penny] Market closed - skipping cycle.")
        return
    mins_to_close = (clock.next_close - clock.timestamp).total_seconds() / 60

    a = c.get_account()
    pv, equity, last_equity = float(a.portfolio_value), float(a.equity), float(a.last_equity)
    log_event(f"[Penny] Portfolio: ${pv:,.2f} | Cash: ${float(a.cash):,.2f}")

    if last_equity > 0 and (last_equity - equity) / last_equity >= MAX_DAILY_LOSS_PCT:
        log_event("[Penny] Daily loss limit hit - no new trades today.")
        return

    positions = penny_positions(c)
    learned = False

    # --- EXITS ---
    for sym, pos in list(positions.items()):
        try:
            price = _price(dc, sym)
            entry = float(pos.avg_entry_price)
            qty = float(pos.qty)
            pnl_pct = (price - entry) / entry

            state = extract_state(sym)
            action = agent.act(state, training=False) if state is not None else 0

            if pnl_pct <= -STOP_LOSS_PCT:
                reason = "stop_loss"
            elif pnl_pct >= TAKE_PROFIT_PCT:
                reason = "take_profit"
            elif action == 2:
                reason = "rl_signal"
            else:
                continue

            c.close_position(sym)
            if state is not None:  # feed the real result back to the agent
                agent.remember(state, 2, pnl_pct * 100, state, True)
                agent.learn()
                learned = True

            pnl = (price - entry) * qty
            log_trade(sym, "SELL", qty, price, pnl=pnl, note=reason)
            log_event(f"[Penny] SELL {sym} @ ${price:.3f} | {pnl_pct:+.2%} | {reason}")
            positions.pop(sym, None)
        except Exception as e:
            log_event(f"[Penny] Exit error {sym}: {e}")

    if learned:
        agent.save()

    # --- ENTRIES ---
    if mins_to_close < NO_NEW_ENTRIES_BEFORE_CLOSE_MIN or len(positions) >= MAX_OPEN_POSITIONS:
        return

    pending = {o.symbol for o in c.get_orders(GetOrdersRequest(status=QueryOrderStatus.OPEN))}
    candidates = []
    for sym in watchlist:
        if sym in positions or sym in pending:
            continue
        state = extract_state(sym)
        if state is None:
            continue
        with torch.no_grad():
            q = agent.policy_net(torch.FloatTensor(state).unsqueeze(0).to(agent.device))[0].cpu().numpy()
        if q.argmax() == 1:  # BUY
            candidates.append((sym, float(q[1] - max(q[0], q[2]))))  # Q-margin as confidence

    if not candidates:
        log_event("[Penny] No buy signals this cycle.")
    candidates.sort(key=lambda x: x[1], reverse=True)

    buying_power = float(a.buying_power)
    for sym, margin in candidates:
        if len(positions) >= MAX_OPEN_POSITIONS:
            break
        try:
            price = _price(dc, sym)
            if price > MAX_PRICE:
                continue
            shares = math.floor(min(pv * MAX_POSITION_PCT, buying_power) / price)
            if shares < 1:
                continue
            c.submit_order(MarketOrderRequest(
                symbol=sym, qty=shares, side=OrderSide.BUY, time_in_force=TimeInForce.DAY,
            ))
            positions[sym] = True
            buying_power -= shares * price
            log_trade(sym, "BUY", shares, price, confidence=margin)
            log_event(
                f"[Penny] BUY {shares}x {sym} @ ${price:.3f} | Q-margin={margin:.3f} "
                f"| SL=${price * (1 - STOP_LOSS_PCT):.3f} TP=${price * (1 + TAKE_PROFIT_PCT):.3f}"
            )
        except Exception as e:
            log_event(f"[Penny] Buy error {sym}: {e}")
