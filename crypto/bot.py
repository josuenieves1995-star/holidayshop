"""
One crypto scalping cycle (runs every ~30 seconds, 24/7):
  1. log trades Alpaca's take-profit orders sold since the last run,
  2. check the exit that isn't waiting at Alpaca (and the 24h safety limit),
  3. let each strategy group buy the coins its rule picks on 5-minute bars,
  4. place each new trade's take profit OR stop loss at Alpaca (per account), so that side
     fills the moment it's reached; the other side is checked every run.
"""
import math
from datetime import datetime, timezone
import re
import time

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest, LimitOrderRequest, StopLimitOrderRequest, GetAssetsRequest
from alpaca.trading.enums import OrderSide, TimeInForce, AssetClass, AssetStatus
from alpaca.data.historical import CryptoHistoricalDataClient
from alpaca.data.requests import CryptoLatestTradeRequest

import journal
import ledger as L
import signals
import strategies
from config import (
    ALPACA_API_KEY, ALPACA_SECRET_KEY, PAPER, UNIVERSE, STRATEGY_START,
    MAX_TRADE, SCALE_UP_AT, SCALED_TRADE_PCT, MIN_ORDER, FEE,
)


def tradable_universe(raw: TradingClient) -> list[str]:
    assets = raw.get_all_assets(GetAssetsRequest(asset_class=AssetClass.CRYPTO, status=AssetStatus.ACTIVE))
    ok = {a["symbol"] for a in assets if a.get("tradable")}
    return [s for s in UNIVERSE if s in ok]


def latest_prices(symbols: list[str]) -> dict[str, float]:
    client = CryptoHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, raw_data=True)
    raw = client.get_crypto_latest_trade(CryptoLatestTradeRequest(symbol_or_symbols=symbols)) or {}
    return {s: float(t["p"]) for s, t in raw.items() if t and "p" in t}


def trade_dollars(acct: L.Account) -> float:
    cap = max(MAX_TRADE, acct.cash * SCALED_TRADE_PCT) if acct.cash >= SCALE_UP_AT else MAX_TRADE
    dollars = min(cap, acct.cash)
    return round(dollars, 2) if dollars >= MIN_ORDER else 0.0


def exit_reason(st: strategies.Strategy, h: L.Holding, price: float) -> str | None:
    change = h.value(price) / h.cost - 1  # after fees
    if change <= -st.stop:
        return f"stop loss hit ({change:+.2%} after fees, limit -{st.stop:.1%})"
    if change >= st.target:
        return f"take profit hit ({change:+.2%} after fees, target +{st.target:.1%})"
    hours = L.hours_held(h)
    if hours >= st.hold_hours:
        return f"safety time limit: held {hours:.0f}h ({change:+.2%} after fees)"
    return None


def _order(client: TradingClient, strategy: str, side: str, account: str, symbol: str,
           notional: float | None = None, qty: float | None = None):
    return client.submit_order(MarketOrderRequest(
        symbol=symbol, side=OrderSide.BUY if side == "buy" else OrderSide.SELL,
        notional=notional, qty=qty, time_in_force=TimeInForce.GTC,
        client_order_id=L.new_order_id(strategy, side, account),
    ))


def _buy(client: TradingClient, strategy: str, account: str, symbol: str, notional: float, price: float):
    """Buy about `notional` dollars now with an immediate-or-cancel limit order 0.3% above the
    last price. (Alpaca rejects plain market buys of a coin while another account has a
    take-profit sell waiting on it - "potential wash trade" - but accepts limit orders.)"""
    def send(limit):
        qty = math.floor(notional / limit * 1e9) / 1e9
        return client.submit_order(LimitOrderRequest(
            symbol=symbol, side=OrderSide.BUY, qty=qty, limit_price=limit,
            time_in_force=TimeInForce.IOC, client_order_id=L.new_order_id(strategy, "buy", account),
        ))
    try:
        return send(float(f"{price * 1.003:.6g}"))
    except Exception as e:
        # "buy limit price should be less than existing sell limit price": price the buy just
        # under that sell order, if that's still at or above the market.
        m = re.search(r'"sell_limit_price":"([0-9.eE+-]+)"', str(e))
        if not m or float(m.group(1)) * 0.9995 < price:
            raise
        return send(float(f"{float(m.group(1)) * 0.9995:.6g}"))


def tp_price(avg_cost_per_coin: float, target: float) -> float:
    """Sell price that gives `target` after both fees (the cost already includes the buy fee)."""
    p = avg_cost_per_coin * (1 + target) / (1 - FEE)
    return float(f"{p:.6g}")


def sl_price(avg_cost_per_coin: float, stop: float) -> float:
    """Sell price that loses `stop` after both fees."""
    p = avg_cost_per_coin * (1 - stop) / (1 - FEE)
    return float(f"{p:.6g}")


def place_guard(client: TradingClient, st: strategies.Strategy, account: str, symbol: str,
                qty: float, avg_cost_per_coin: float) -> bool:
    """Put the account's exit order at Alpaca: the take profit (limit sell) or the stop loss
    (stop-limit sell, limit 0.5% under the stop so it still fills in a fast drop)."""
    qty = math.floor(qty * 1e9) / 1e9
    if qty <= 0:
        return False
    try:
        if st.guard == "stop":
            stop = sl_price(avg_cost_per_coin, st.stop)
            client.submit_order(StopLimitOrderRequest(
                symbol=symbol, qty=qty, side=OrderSide.SELL, time_in_force=TimeInForce.GTC,
                stop_price=stop, limit_price=float(f"{stop * 0.995:.6g}"),
                client_order_id=L.new_order_id(st.key, "sl", account),
            ))
        else:
            client.submit_order(LimitOrderRequest(
                symbol=symbol, qty=qty, side=OrderSide.SELL, time_in_force=TimeInForce.GTC,
                limit_price=tp_price(avg_cost_per_coin, st.target),
                client_order_id=L.new_order_id(st.key, "tp", account),
            ))
        return True
    except Exception as e:
        print(f"[Crypto] {'Stop' if st.guard == 'stop' else 'Take-profit'} order failed {account} {symbol}: {e}")
        return False


def release(raw: TradingClient, order_ids: list) -> bool:
    """Cancel a trade's exit orders at Alpaca so the bot can sell. False if one already sold."""
    for oid in order_ids:
        try:
            raw.cancel_order_by_id(oid)
        except Exception:
            pass
    for _ in range(5):
        statuses = [raw.get_order_by_id(oid)["status"] for oid in order_ids]
        if any(s in ("filled", "partially_filled") for s in statuses):
            return False
        if all(s in ("canceled", "expired", "rejected") for s in statuses):
            return True
        time.sleep(1)
    return False


def sell_orphans(client: TradingClient, raw: TradingClient, book, prices: dict):
    """Exit orders still waiting for coins whose account's books moved on to another coin:
    cancel them and sell those coins at market for that account. The ledger credits the sale
    to the account (as a sale of a coin it no longer tracks), so its money comes back."""
    for acct_id, sym, oid, qty, key in book.orphans:
        qty = math.floor(qty * 1e9) / 1e9
        if qty <= 0 or qty * prices.get(sym, 0) < MIN_ORDER:
            continue
        if not release(raw, [oid]):
            continue
        try:
            _order(client, key, "sell", acct_id, sym, qty=qty)
            print(f"[Crypto] {acct_id}: sold {qty:g} {sym} left from an earlier trade (its books had moved on)")
        except Exception as e:
            print(f"[Crypto] {acct_id}: couldn't sell leftover {sym}: {e}")


def _free_coins(raw: TradingClient, book) -> dict:
    """Coins not tied up in exit orders waiting at Alpaca."""
    free = L.account_qty(raw)
    for h in book.holdings.values():
        free[h.symbol] = free.get(h.symbol, 0.0) - h.guard_qty
    return free


def run_cycle() -> tuple:
    client = TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=PAPER)
    raw = L.raw_client()
    universe = tradable_universe(raw)
    for oid in L.stale_reset_orders(raw):   # exit orders of trades from before an account reset
        try:
            raw.cancel_order_by_id(oid)
            print(f"[Crypto] Cancelled order {oid} left from before an account reset")
        except Exception as e:
            print(f"[Crypto] Couldn't cancel pre-reset order {oid}: {e}")
    journal.forget_reset_entries()
    book = L.load(raw)
    journal.record_auto_exits(book)
    sell_orphans(client, raw, book, latest_prices(sorted({o[1] for o in book.orphans})) if book.orphans else {})
    free = _free_coins(raw, book)

    sigs = signals.fetch_signals(universe)
    prices = latest_prices(sorted(set(universe) | {h.symbol for h in book.holdings.values()}))
    trend = [f"{sym.split('/')[0]} {t['below_high24']:+.1%}/RSI{t['rsi_1h']:.0f}/{t['ema20_1h_slope']:+.2%}"
             for sym, sg in sorted(sigs.items()) if (t := sg.get("trend"))]
    btc = next((sg for sg in sigs.values() if sg.get("btc24") is not None), {})
    print(f"[Crypto] strength (from 24h high / hourly RSI / hourly trend): {' | '.join(trend) or 'no data'}"
          + (f" | BTC {btc['btc24']:+.1%} 24h, {btc.get('btc1h') or 0:+.1%} 1h" if btc else " | BTC n/a"))
    if falling := strategies.market_falling(sigs):
        print(f"[Crypto] Market filter: {falling} - no new buys this cycle (open trades still managed).")
    print(f"[Crypto] {len(universe)} coins | {len(book.holdings)} open trades | "
          f"{sum(1 for a in book.accounts.values() if not a.busy)} idle accounts")

    # --- EXITS: whichever exit isn't waiting at Alpaca is checked here, plus the safety limit ---
    for acct_id, h in list(book.holdings.items()):
        if book.accounts[acct_id].reserved or h.symbol not in prices:
            continue
        st = strategies.for_holding(h)
        price = prices[h.symbol]
        reason = exit_reason(st, h, price)
        jumped = h.sl_id and h.sl_limit and price < h.sl_limit   # fell past the stop-limit: sell now
        alpaca_has_it = reason and ((h.tp_id and reason.startswith("take profit"))
                                    or (h.sl_id and reason.startswith("stop loss") and not jumped))
        if h.sl_id and st.guard == "tp" and not reason:
            # A stop order left from the round-3 test: its limit sits under the market, which
            # makes Alpaca reject other accounts' buys of this coin. Swap it for a take profit.
            if release(raw, [h.sl_id]):
                free[h.symbol] = free.get(h.symbol, 0.0) + h.sl_qty
                h.sl_id, h.sl_qty, h.sl_limit = None, 0.0, 0.0
            else:
                continue
        if reason and reason.startswith("stop loss") and h.last_buy_at and h.last_buy_px and \
                (datetime.now(timezone.utc) - h.last_buy_at).total_seconds() < 120 and \
                price >= h.last_buy_px * (1 - st.stop / 2):
            # Safety net: a stop loss within 2 minutes of a buy while the price is still near
            # that buy's price means the books are wrong (see ledger: freed holdings), not the market.
            print(f"[Crypto] {acct_id} {h.symbol}: stop loss right after buying with the price near the "
                  f"buy price - books look wrong, not selling.")
            reason = None
        if not reason or alpaca_has_it:
            if not h.guard_ids:
                qty = min(h.qty, free.get(h.symbol, 0.0))
                if place_guard(client, st, acct_id, h.symbol, qty, h.avg_price):
                    free[h.symbol] = free.get(h.symbol, 0.0) - qty
            continue
        if h.guard_ids:
            if not release(raw, h.guard_ids):
                print(f"[Crypto] {acct_id} {h.symbol}: Alpaca's exit order filled or couldn't be cancelled - checking next run.")
                continue
            free[h.symbol] = free.get(h.symbol, 0.0) + h.guard_qty
            time.sleep(1)
        qty = math.floor(min(h.qty, free.get(h.symbol, 0.0)) * 1e9) / 1e9
        if qty <= 0:
            print(f"[Crypto] {acct_id} {h.symbol}: not in the Alpaca account - skipping.")
            continue
        try:
            _order(client, st.key, "sell", acct_id, h.symbol, qty=qty)
            free[h.symbol] = free.get(h.symbol, 0.0) - qty
            cost, proceeds = h.cost, h.value(prices[h.symbol])
            balance = book.note_sell(h, prices[h.symbol])
            journal.record_exit(acct_id, st.name, h.symbol, cost, proceeds, prices[h.symbol],
                                reason, h.opened_at, balance)
        except Exception as e:
            print(f"[Crypto] Sell error {acct_id} {h.symbol}: {e}")

    # --- ENTRIES: every idle account buys every run. Its own trigger picks the coin when it
    # fires (no signal, no buy; nothing at all while the market filter is on).
    # Followers copy the best accounts' rules.
    ranking = strategies.ranked(book, STRATEGY_START)
    plans, taken = [], {}
    for st in strategies.STRATEGIES:
        acct = book.accounts[st.account]
        if acct.busy or acct.cash < MIN_ORDER:
            continue
        rules, note = (strategies.copy_target(st, ranking) if st.rule == "follow" else (st, ""))
        fam = taken.setdefault(rules.rule, set())
        sym, why = strategies.choose(rules, sigs, fam)
        if sym:
            fam.add(sym)
            plans.append((rules, acct, sym, f"{why} ({note})" if note else why, st.name))
            acct.symbol = sym  # hold the slot while planning

    bought = []
    for st, acct, sym, why, label in plans:
        acct.symbol = None
        dollars = trade_dollars(acct)
        price = prices.get(sym)
        if dollars <= 0 or not price:
            continue
        notional = math.floor(dollars / (1 + FEE) * 100) / 100  # leave room for the buy fee
        try:
            balance_before = acct.cash
            order = _buy(client, st.key, acct.id, sym, notional, price)
            book.note_buy(acct, sym, dollars)
            journal.record_entry(acct.id, label, sym, dollars, price, why,
                                 st.stop, st.target, st.hold_hours, balance_before, st.guard)
            bought.append((st, acct.id, sym, str(order.id)))
        except Exception as e:
            print(f"[Crypto] Buy error {acct.id} {sym}: {e}")

    # --- EXIT ORDERS for the new trades, placed at Alpaca as soon as each buy fills ---
    if bought:
        filled = []
        for st, acct_id, sym, oid in bought:
            for _ in range(5):
                o = raw.get_order_by_id(oid)
                if o["status"] in ("filled", "canceled", "expired") and float(o.get("filled_qty") or 0) > 0:
                    filled.append((st, acct_id, sym, float(o["filled_qty"]), float(o["filled_avg_price"])))
                    break
                if o["status"] in ("canceled", "expired", "rejected"):
                    break   # the limit buy didn't fill: nothing bought
                time.sleep(1)
        if filled:
            time.sleep(1)
            free = _free_coins(raw, L.load(raw))
            for st, acct_id, sym, qty, px in filled:
                qty = min(qty, free.get(sym, 0.0))
                if place_guard(client, st, acct_id, sym, qty, px * (1 + FEE)):
                    free[sym] = free.get(sym, 0.0) - qty
        if len(filled) < len(bought):
            print(f"[Crypto] {len(bought) - len(filled)} buys not filled yet - their exit orders go in next run.")

    if not plans:
        print("[Crypto] No buy signals this cycle.")
    return book, prices
