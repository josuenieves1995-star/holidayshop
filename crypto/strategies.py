"""
Crypto strategy experiment. The 30 accounts are split into groups that each test one
idea. Every idea is a simple, explainable rule on 1-hour price bars, so if one shows an
edge it's clear what it is and it can be carried to a real account.

A strategy only has an edge if it beats C5, which just buys and holds coins.
To try a new idea, change a group here and move STRATEGY_START in config.py forward.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Strategy:
    key: str
    name: str
    idea: str
    accounts: tuple
    stop: float          # sell at this loss
    target: float        # sell at this gain
    hold_hours: int      # sell after this long (0 = never: buy and hold)

    def describe(self) -> str:
        if self.hold_hours == 0:
            return f"{self.idea}; never sells"
        return f"{self.idea}; exits -{self.stop:.1%} / +{self.target:.1%} / {self.hold_hours}h"


def _accts(first: int, last: int) -> tuple:
    return tuple(f"C{i:02d}" for i in range(first, last + 1))


STRATEGIES = [
    Strategy("C1", "Trend following", "buy coins in an uptrend (price > 50h avg, 20h avg > 50h avg, up over 24h)",
             _accts(1, 6), stop=0.03, target=0.06, hold_hours=48),
    Strategy("C2", "Dip buying", "buy oversold coins (1h RSI below 30)",
             _accts(7, 12), stop=0.03, target=0.03, hold_hours=24),
    Strategy("C3", "Breakouts", "buy when price breaks above its 24h high",
             _accts(13, 18), stop=0.025, target=0.05, hold_hours=24),
    Strategy("C4", "Momentum leaders", "buy the 3 strongest coins of the last 24h (if up 2%+)",
             _accts(19, 24), stop=0.04, target=0.08, hold_hours=72),
    Strategy("C5", "Buy & hold (benchmark)", "hold BTC, ETH and SOL",
             _accts(25, 30), stop=1.0, target=1e9, hold_hours=0),
]

BENCHMARK = STRATEGIES[-1]
_BY_ACCOUNT = {a: s for s in STRATEGIES for a in s.accounts}


def for_account(account_id: str) -> Strategy:
    return _BY_ACCOUNT[account_id]


def wants(strategy: Strategy, sig: dict, leaders: list) -> str | None:
    """Why this strategy would buy the coin described by `sig`, or None."""
    k = strategy.key
    if k == "C1" and sig["close"] > sig["ema50"] and sig["ema20"] > sig["ema50"] and sig["ret24"] > 0:
        return (f"uptrend: price {sig['close'] / sig['ema50'] - 1:+.1%} vs 50h avg, "
                f"20h avg above 50h avg, {sig['ret24']:+.1%} over 24h")
    if k == "C2" and sig["rsi"] < 30:
        return f"oversold: 1h RSI {sig['rsi']:.0f}, {sig['ret24']:+.1%} over 24h"
    if k == "C3" and sig["close"] > sig["high24"]:
        return f"breakout: price {sig['close'] / sig['high24'] - 1:+.2%} above its 24h high"
    if k == "C4" and sig["symbol"] in leaders:
        return f"momentum leader: {sig['ret24']:+.1%} over 24h (top 3 coins)"
    return None
