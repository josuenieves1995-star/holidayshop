from config import (
    MAX_POSITION_PCT, MAX_OPEN_POSITIONS,
    STOP_LOSS_PCT, TAKE_PROFIT_PCT, MAX_DAILY_LOSS_PCT,
)


def daily_loss_pct(acct: dict) -> float:
    """Loss since yesterday's close, as a fraction (positive = down)."""
    last = acct["last_equity"]
    if last <= 0:
        return 0.0
    return (last - acct["equity"]) / last


def is_daily_loss_limit_hit(acct: dict, limit: float = MAX_DAILY_LOSS_PCT) -> bool:
    return daily_loss_pct(acct) >= limit


def position_dollars(portfolio_value: float, pct: float = MAX_POSITION_PCT) -> float:
    return portfolio_value * pct


def stop_loss_price(entry_price: float, pct: float = STOP_LOSS_PCT) -> float:
    return round(entry_price * (1 - pct), 4)


def take_profit_price(entry_price: float, pct: float = TAKE_PROFIT_PCT) -> float:
    return round(entry_price * (1 + pct), 4)


def should_stop_out(current_price: float, entry_price: float, pct: float = STOP_LOSS_PCT) -> bool:
    return current_price <= stop_loss_price(entry_price, pct)


def should_take_profit(current_price: float, entry_price: float, pct: float = TAKE_PROFIT_PCT) -> bool:
    return current_price >= take_profit_price(entry_price, pct)


def can_open_position(open_count: int, limit: int = MAX_OPEN_POSITIONS) -> bool:
    return open_count < limit
