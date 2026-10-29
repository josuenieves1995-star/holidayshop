"""
Fast-trading accounts (A46-A60): in and out within an hour.

Each run (every 30 minutes during market hours) looks at 5-minute bars and buys whole
shares with a bracket order, so Alpaca itself sells within seconds of the take-profit or
stop-loss price being hit. Anything still open after its time limit (60 minutes) - or in
the last 15 minutes of the day - is sold here at the next run.

Usage: python fast.py once
"""
import time
from datetime import datetime, timedelta, timezone

import pandas as pd
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit
from alpaca.data.enums import DataFeed

import broker
import journal
import ledger as ledger_mod
import risk
import strategies
from config import ALPACA_API_KEY, ALPACA_SECRET_KEY, WATCHLIST
from logger import log_event

AGENT = "fast"
NO_ENTRIES_LAST_MIN = 45    # don't start a fast trade this close to the close
CLOSE_OUT_MIN = 15          # sell anything still open this close to the close


def _rsi(close: pd.Series, n: int = 14) -> float:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return float((100 - 100 / (1 + up / dn.replace(0, 1e-12))).iloc[-1])


def intraday(symbols: list[str]) -> dict[str, dict]:
    """Today's 5-minute bars (free IEX feed) -> price, VWAP, 15-min move, RSI, volume ratio."""
    if not symbols:
        return {}
    client = StockHistoricalDataClient(ALPACA_API_KEY, ALPACA_SECRET_KEY, raw_data=True)
    end = datetime.now(timezone.utc)
    raw = client.get_stock_bars(StockBarsRequest(
        symbol_or_symbols=symbols, timeframe=TimeFrame(5, TimeFrameUnit.Minute),
        start=end - timedelta(hours=8), end=end, feed=DataFeed.IEX,
    )) or {}
    out = {}
    for sym, bars in raw.items():
        if len(bars) < 15:
            continue
        df = pd.DataFrame(sorted(bars, key=lambda b: b["t"]))
        df["day"] = df["t"].str[:10]
        today = df[df["day"] == df["day"].iloc[-1]]
        close, vol = df["c"].astype(float), df["v"].astype(float)
        tp = (today["h"] + today["l"] + today["c"]).astype(float) / 3
        vwap = float((tp * today["v"]).sum() / max(today["v"].sum(), 1))
        out[sym] = {
            "price": float(close.iloc[-1]),
            "vwap": vwap,
            "ret15": float(close.iloc[-1] / close.iloc[-4] - 1),
            "rsi5": _rsi(close),
            "vol_ratio": float(vol.iloc[-3:].mean() / max(vol.iloc[-23:-3].mean(), 1)),
        }
    return out


def signal_reason(kind: str, s: dict) -> str | None:
    if kind == "momentum" and s["price"] > s["vwap"] and s["ret15"] >= 0.003:
        return (f"momentum: {s['ret15']:+.2%} in 15 min, price {s['price'] / s['vwap'] - 1:+.2%} "
                f"above today's VWAP")
    if kind == "dip" and s["rsi5"] < 30:
        return f"dip: 5-minute RSI {s['rsi5']:.0f}, {s['ret15']:+.2%} in 15 min"
    if kind == "penny_momentum" and s["ret15"] >= 0.01 and s["vol_ratio"] >= 1.2:
        return f"penny momentum: {s['ret15']:+.2%} in 15 min on {s['vol_ratio']:.1f}x volume"
    return None


def _penny_watchlist() -> list[str]:
    """Today's penny watchlist, saved by the penny bot's morning prep."""
    import json
    from zoneinfo import ZoneInfo
    from penny.config import WATCHLIST_FILE
    try:
        with open(WATCHLIST_FILE, encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return []
    today = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    return saved.get("symbols", []) if saved.get("date") == today else []


def run_cycle():
    client, raw = broker.get_client(), broker.get_raw_client()
    is_open, mins_to_close = broker.market_status(client)
    if not is_open:
        log_event("[Fast] Market closed - skipping.")
        return

    book = ledger_mod.load(raw)
    held = broker.account_qty(raw)
    fast_groups = [s for s in strategies.STRATEGIES if s.style == "fast"]

    penny_list = _penny_watchlist()
    data = intraday(sorted(set(WATCHLIST) | set(penny_list) | {h.symbol for h in book.held_by(AGENT).values()}))

    # --- EXITS: time limit / end of day (target and stop are handled by Alpaca) ---
    for acct_id, h in list(book.held_by(AGENT).items()):
        st = strategies.for_account(acct_id)
        ex = st.exits[AGENT]
        mins = (datetime.now(timezone.utc) - h.opened_at).total_seconds() / 60 if h.opened_at else 999
        if mins < ex.hold_minutes and mins_to_close > CLOSE_OUT_MIN:
            continue
        price = data.get(h.symbol, {}).get("price") or broker.get_latest_price(h.symbol, broker.get_data_client())
        change = price / h.avg_price - 1
        reason = (f"time limit: held {mins:.0f} min ({change:+.2%})" if mins >= ex.hold_minutes
                  else f"end of day: fast trades don't stay overnight ({change:+.2%})")
        try:
            for leg in h.leg_ids:  # release the shares held by the auto-exit orders
                broker.cancel(client, leg)
            if h.leg_ids:
                time.sleep(2)
            qty = min(h.qty, held.get(h.symbol, 0.0))
            if qty <= 0:
                continue
            broker.sell(client, AGENT, acct_id, h.symbol, qty)
            held[h.symbol] = held.get(h.symbol, 0.0) - qty
            balance = book.note_sell(h, price)
            journal.record_exit(AGENT, acct_id, h.symbol, qty, h.avg_price, price, reason,
                                h.opened_at, balance, st.name)
        except Exception as e:
            log_event(f"[Fast] Exit error {h.symbol} ({acct_id}): {e}")

    # --- ENTRIES ---
    if mins_to_close < NO_ENTRIES_LAST_MIN:
        log_event("[Fast] Too close to the close for new fast trades.")
        return
    bought = 0
    for st in fast_groups:
        ex = st.exits[AGENT]
        universe = penny_list if st.signal == "penny_momentum" else WATCHLIST
        picks = []
        for sym in universe:
            s = data.get(sym)
            why = signal_reason(st.signal, s) if s else None
            if why:
                picks.append((sym, s, why))
        picks.sort(key=lambda p: abs(p[1]["ret15"]), reverse=True)
        for sym, s, why in picks:
            if sym in book.symbols_in(st.accounts):
                continue
            acct = book.idle_account(st.accounts, AGENT, len(st.accounts))
            if acct is None:
                break
            dollars = risk.trade_dollars(acct)
            qty = int(dollars // s["price"])  # bracket orders need whole shares
            if qty < 1:
                continue
            tp, sl = s["price"] * (1 + ex.target), s["price"] * (1 - ex.stop)
            try:
                broker.buy_bracket(client, AGENT, acct.id, sym, qty, tp, sl)
                spent = qty * s["price"]
                balance_before = acct.cash
                book.note_buy(acct, AGENT, sym, spent)
                bought += 1
                journal.record_entry(AGENT, acct.id, sym, spent, s["price"], 0.0, [why],
                                     sl, tp, 0, balance_before, st.name, hold_minutes=ex.hold_minutes)
            except Exception as e:
                log_event(f"[Fast] Buy error {sym} ({acct.id}): {e}")
    if not bought:
        log_event("[Fast] No fast-trade signals this run.")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "once":
        run_cycle()
    else:
        print(__doc__)
