"""
One crypto trading cycle: check every open trade against its strategy's exits, then let
each strategy group buy the coins its rule picks. Crypto trades 24/7, so there's no
market-hours check. Self-contained, so it runs as a one-off cloud job.
"""
import math

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest, GetAssetsRequest
from alpaca.trading.enums import OrderSide, TimeInForce, AssetClass, AssetStatus
from alpaca.data.historical import CryptoHistoricalDataClient
from alpaca.data.requests import CryptoLatestTradeRequest

import journal
import ledger as L
import signals
import strategies
from config import (
    ALPACA_API_KEY, ALPACA_SECRET_KEY, PAPER, UNIVERSE, BENCHMARK_COINS,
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
    if st.hold_hours == 0:
        return None  # benchmark: buy and hold
    change = h.value(price) / h.cost - 1  # after fees
    if change <= -st.stop:
        return f"stop loss hit ({change:+.1%} after fees, limit -{st.stop:.1%})"
    if change >= st.target:
        return f"take profit hit ({change:+.1%} after fees, target +{st.target:.1%})"
    hours = L.hours_held(h)
    if hours >= st.hold_hours:
        return f"time limit: held {hours:.0f}h ({change:+.1%} after fees)"
    return None


def _order(client: TradingClient, strategy: str, side: str, account: str, symbol: str,
           notional: float | None = None, qty: float | None = None):
    client.submit_order(MarketOrderRequest(
        symbol=symbol, side=OrderSide.BUY if side == "buy" else OrderSide.SELL,
        notional=notional, qty=qty, time_in_force=TimeInForce.GTC,
        client_order_id=L.new_order_id(strategy, side, account),
    ))


def run_cycle() -> tuple:
    client = TradingClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, paper=PAPER)
    raw = L.raw_client()
    universe = tradable_universe(raw)
    book = L.load(raw)
    held = L.account_qty(raw)

    sigs = signals.fetch_signals(universe)
    prices = latest_prices(sorted(set(universe) | {h.symbol for h in book.holdings.values()}))
    print(f"[Crypto] {len(universe)} coins | {len(book.holdings)} open trades | "
          f"{sum(1 for a in book.accounts.values() if not a.busy)} idle accounts")

    # --- EXITS ---
    for acct_id, h in list(book.holdings.items()):
        if book.accounts[acct_id].reserved or h.symbol not in prices:
            continue
        st = strategies.for_account(acct_id)
        reason = exit_reason(st, h, prices[h.symbol])
        if not reason:
            continue
        qty = math.floor(min(h.qty, held.get(h.symbol, 0.0)) * 1e9) / 1e9
        if qty <= 0:
            print(f"[Crypto] {acct_id} {h.symbol}: not in the Alpaca account - skipping.")
            continue
        try:
            _order(client, st.key, "sell", acct_id, h.symbol, qty=qty)
            held[h.symbol] = held.get(h.symbol, 0.0) - qty
            cost, proceeds = h.cost, h.value(prices[h.symbol])
            balance = book.note_sell(h, prices[h.symbol])
            journal.record_exit(acct_id, st.name, h.symbol, cost, proceeds, prices[h.symbol],
                                reason, h.opened_at, balance)
        except Exception as e:
            print(f"[Crypto] Sell error {acct_id} {h.symbol}: {e}")

    # --- ENTRIES ---
    leaders = signals.momentum_leaders(sigs)
    plans = []  # (strategy, account-chooser, symbol, reason)
    bench = strategies.BENCHMARK
    for acct_id, coin in zip(bench.accounts, BENCHMARK_COINS):
        acct = book.accounts[acct_id]
        if not acct.busy and not acct.trades and coin in prices:
            plans.append((bench, acct, coin, "benchmark: buy and hold to compare the strategies against"))
    for st in strategies.STRATEGIES:
        if st is bench:
            continue
        for sym, sig in sorted(sigs.items(), key=lambda kv: kv[1]["ret24"], reverse=True):
            why = strategies.wants(st, sig, leaders)
            if why and sym not in book.symbols_in(st.accounts):
                acct = book.idle_account(st.accounts)
                if acct is None:
                    break
                plans.append((st, acct, sym, why))
                acct.symbol = sym  # hold the slot while planning

    for st, acct, sym, why in plans:
        acct.symbol = None
        dollars = trade_dollars(acct)
        price = prices.get(sym)
        if dollars <= 0 or not price:
            continue
        notional = math.floor(dollars / (1 + FEE) * 100) / 100  # leave room for the buy fee
        try:
            balance_before = acct.cash
            _order(client, st.key, "buy", acct.id, sym, notional=notional)
            book.note_buy(acct, sym, dollars)
            journal.record_entry(acct.id, st.name, sym, dollars, price, why,
                                 st.stop, st.target, st.hold_hours, balance_before)
        except Exception as e:
            print(f"[Crypto] Buy error {acct.id} {sym}: {e}")

    if not plans:
        print("[Crypto] No buy signals this cycle.")
    return book, prices
