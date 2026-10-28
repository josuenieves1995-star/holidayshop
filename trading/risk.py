"""Shared exit and sizing rules, used by both bots."""
from config import (
    MAX_TRADE, SCALE_UP_AT, SCALED_TRADE_PCT, MIN_ORDER, MAX_DAY_TRADES,
)
from ledger import Ledger, Account, Holding, opened_today, trading_days_held


def exit_reason(h: Holding, price: float, stop_pct: float, target_pct: float,
                max_hold_days: int, model_says_sell: bool = False,
                mins_to_close: float = 999) -> str | None:
    """Why this position should be sold now, or None to keep holding.
    max_hold_days=0 means a same-day trade: sell in the last half hour."""
    change = price / h.avg_price - 1
    if change <= -stop_pct:
        return f"stop loss hit ({change:+.1%}, limit -{stop_pct:.1%})"
    if change >= target_pct:
        return f"take profit hit ({change:+.1%}, target +{target_pct:.1%})"
    days = trading_days_held(h.opened_at)
    if max_hold_days == 0 and (mins_to_close <= 30 or days >= 1):
        return f"end of day: same-day strategy sells before the close ({change:+.1%})"
    if max_hold_days > 0 and days >= max_hold_days:
        return f"time limit: held {days} trading days ({change:+.1%}), freeing the account for a new trade"
    if model_says_sell:
        return f"model switched to SELL ({change:+.1%})"
    return None


def day_trade_blocked(ledger: Ledger, h: Holding) -> bool:
    """Selling a position bought today is a day trade; a small real account gets 3 per 5 days.
    Off (MAX_DAY_TRADES = None) while paper trading."""
    if MAX_DAY_TRADES is None:
        return False
    return opened_today(h) and ledger.accounts[h.account].day_trades_5d() >= MAX_DAY_TRADES


def max_trade(acct: Account) -> float:
    """$100 per trade until the account reaches $1,000; then 25% of it (at least $100)."""
    if acct.cash >= SCALE_UP_AT:
        return round(max(MAX_TRADE, acct.cash * SCALED_TRADE_PCT), 2)
    return MAX_TRADE


def trade_dollars(acct: Account) -> float:
    """Dollars this account can put into its next trade: all of its money, up to the cap."""
    dollars = min(max_trade(acct), acct.cash)
    return round(dollars, 2) if dollars >= MIN_ORDER else 0.0
