"""
One crypto scalping cycle (runs every hour, 24/7):
  1. log trades Alpaca's take-profit orders sold since the last run,
  2. check every open trade's stop loss (and the 24h safety limit),
  3. let each strategy group buy the coins its rule picks on 5-minute bars,
  4. place each new trade's take profit at Alpaca, so it fills the moment it's reached.
"""
import math
import time

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest, LimitOrderRequest, GetAssetsRequest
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


def tp_price(avg_cost_per_coin: float, target: float) -> float:
    """Sell price that gives `target` after both fees (the cost already includes the buy fee)."""
    p = avg_cost_per_coin * (1 + target) / (1 - FEE)
    return float(f"{p:.6g}")


def place_tp(client: TradingClient, st: strategies.Strategy, account: str, symbol: str,
             qty: float, avg_cost_per_coin: float) -> bool:
    qty = math.floor(qty * 1e9) / 1e9
    if qty <= 0:
        return False
    try:
        client.submit_order(LimitOrderRequest(
            symbol=symbol, qty=qty, side=OrderSide.SELL, time_in_force=TimeInForce.GTC,
            limit_price=tp_price(avg_cost_per_coin, st.target),
            client_order_id=L.new_order_id(st.key, "tp", account),
        ))
        return True
    except Exception as e:
        print(f"[Crypto] Take-profit order failed {account} {symbol}: {e}")
        return False


def release_tp(raw: TradingClient, order_id: str) -> bool:
    """Cancel a take-profit order so the bot can sell. False if it already sold."""
    try:
        raw.cancel_order_by_id(order_id)
    except Exception:
        pass
    for _ in range(5):
        status = raw.get_order_by_id(order_id)["status"]
        if status in ("filled", "partially_filled"):
            return False
        if status in ("canceled", "expired", "rejected"):
            return True
        time.sleep(1)
    return False


def run_cycle() -> tuple:
    client = TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=PAPER)
    raw = L.raw_client()
    universe = tradable_universe(raw)
    book = L.load(raw)
    journal.record_auto_exits(book)
    held = L.account_qty(raw)
    free = dict(held)  # coins not tied up in take-profit orders
    for h in book.holdings.values():
        if h.tp_id:
            free[h.symbol] = free.get(h.symbol, 0.0) - h.tp_qty

    sigs = signals.fetch_signals(universe)
    prices = latest_prices(sorted(set(universe) | {h.symbol for h in book.holdings.values()}))
    print(f"[Crypto] {len(universe)} coins | {len(book.holdings)} open trades | "
          f"{sum(1 for a in book.accounts.values() if not a.busy)} idle accounts")

    # --- EXITS: stop loss and safety limit (the take profit waits at Alpaca) ---
    for acct_id, h in list(book.holdings.items()):
        if book.accounts[acct_id].reserved or h.symbol not in prices:
            continue
        st = strategies.for_holding(h)
        reason = exit_reason(st, h, prices[h.symbol])
        if not reason or (h.tp_id and reason.startswith("take profit")):
            tp_qty = min(h.qty, free.get(h.symbol, 0.0))
            if not h.tp_id and place_tp(client, st, acct_id, h.symbol, tp_qty, h.avg_price):
                free[h.symbol] = free.get(h.symbol, 0.0) - tp_qty
            continue
        if h.tp_id:
            if not release_tp(raw, h.tp_id):
                print(f"[Crypto] {acct_id} {h.symbol}: take profit filled or couldn't be cancelled - checking next run.")
                continue
            free[h.symbol] = free.get(h.symbol, 0.0) + h.tp_qty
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
    # fires; otherwise the coin closest to the trigger (labelled, so both can be compared).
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
            order = _order(client, st.key, "buy", acct.id, sym, notional=notional)
            book.note_buy(acct, sym, dollars)
            journal.record_entry(acct.id, label, sym, dollars, price, why,
                                 st.stop, st.target, st.hold_hours, balance_before)
            bought.append((st, acct.id, sym, str(order.id)))
        except Exception as e:
            print(f"[Crypto] Buy error {acct.id} {sym}: {e}")

    # --- TAKE PROFITS for the new trades, placed at Alpaca as soon as each buy fills ---
    if bought:
        filled = []
        for st, acct_id, sym, oid in bought:
            for _ in range(5):
                o = raw.get_order_by_id(oid)
                if o["status"] == "filled":
                    filled.append((st, acct_id, sym, float(o["filled_qty"]), float(o["filled_avg_price"])))
                    break
                time.sleep(1)
        if filled:
            time.sleep(1)
            free = L.account_qty(raw)
            for h in L.load(raw).holdings.values():
                if h.tp_id:
                    free[h.symbol] = free.get(h.symbol, 0.0) - h.tp_qty
            for st, acct_id, sym, qty, px in filled:
                qty = min(qty, free.get(sym, 0.0))
                if place_tp(client, st, acct_id, sym, qty, px * (1 + FEE)):
                    free[sym] = free.get(sym, 0.0) - qty
        if len(filled) < len(bought):
            print(f"[Crypto] {len(bought) - len(filled)} buys not filled yet - their take profits go in next run.")

    if not plans:
        print("[Crypto] No buy signals this cycle.")
    return book, prices
