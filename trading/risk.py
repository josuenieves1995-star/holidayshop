"""Shared exit and sizing rules, used by both bots."""
from config import TRADE_SIZE, MIN_ORDER, MAX_DAY_TRADES, PAUSE_BELOW_EQUITY
from ledger import Ledger, Holding, opened_today, trading_days_held


def exit_reason(h: Holding, price: float, stop_pct: float, target_pct: float,
                max_hold_days: int, model_says_sell: bool = False) -> str | None:
    """Why this position should be sold now, or None to keep holding."""
    change = price / h.avg_price - 1
    if change <= -stop_pct:
        return f"stop loss hit ({change:+.1%}, limit -{stop_pct:.0%})"
    if change >= target_pct:
        return f"take profit hit ({change:+.1%}, target +{target_pct:.0%})"
    days = trading_days_held(h.opened_at)
    if days >= max_hold_days:
        return f"time limit: held {days} trading days ({change:+.1%}), freeing cash for new trades"
    if model_says_sell:
        return f"model switched to SELL ({change:+.1%})"
    return None


def day_trade_blocked(ledger: Ledger, h: Holding) -> bool:
    """Selling a position bought today is a day trade; small accounts get 3 per 5 days."""
    return opened_today(h) and ledger.day_trades_5d >= MAX_DAY_TRADES


def trade_dollars(ledger: Ledger, equity: float) -> float:
    """Dollars for the next buy (0 if the bots shouldn't buy)."""
    if equity < PAUSE_BELOW_EQUITY:
        return 0.0
    dollars = min(TRADE_SIZE, ledger.cash)
    return dollars if dollars >= MIN_ORDER else 0.0
