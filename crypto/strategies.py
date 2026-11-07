"""
Crypto scalping experiment. The 30 accounts are split into 5 groups of 6. Each group
buys on a short-term rule (5-minute price bars) and exits on a take profit or a stop
loss. The take profit is placed at Alpaca right after the buy, so it fills the moment
the price gets there, even between runs. The stop is checked every run (Alpaca has no
stop + target pair for crypto). A 24-hour limit only frees an account that got stuck.

Targets and stops are measured after the 0.25% fee per buy and per sell (0.5% a round
trip), so a +0.8% target needs the price to rise about 1.3%.

X5 learns from the others: it uses the buy rule with the best average return so far.

To try a new idea, change a group here and move STRATEGY_START in config.py forward.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Strategy:
    key: str
    name: str
    idea: str
    accounts: tuple
    rule: str            # buy rule: "momentum", "dip", "breakout" or "best" (follow the leader)
    stop: float          # sell at this loss (after fees)
    target: float        # sell at this gain (after fees)
    hold_hours: float = 24   # safety limit only

    def describe(self) -> str:
        return f"{self.idea}; take profit +{self.target:.1%}, stop -{self.stop:.1%} (after fees)"


def _accts(first: int, last: int) -> tuple:
    return tuple(f"C{i:02d}" for i in range(first, last + 1))


STRATEGIES = [
    Strategy("X1", "Momentum scalp", "buy coins up 0.3%+ in 15 min and above their 1h average",
             _accts(1, 6), "momentum", stop=0.008, target=0.008),
    Strategy("X2", "Dip scalp", "buy coins whose 5-minute RSI drops below 30",
             _accts(7, 12), "dip", stop=0.010, target=0.008),
    Strategy("X3", "Breakout scalp", "buy when price breaks above its last-hour high",
             _accts(13, 18), "breakout", stop=0.008, target=0.010),
    Strategy("X4", "Momentum, bigger target", "same buys as X1, aiming higher",
             _accts(19, 24), "momentum", stop=0.012, target=0.015),
    Strategy("X5", "Follow the best", "uses whichever buy rule (X1-X4) has the best average return so far",
             _accts(25, 30), "best", stop=0.010, target=0.010),
]

LEARNERS = [s for s in STRATEGIES if s.rule != "best"]
MIN_TRADES_TO_FOLLOW = 5
_BY_ACCOUNT = {a: s for s in STRATEGIES for a in s.accounts}
_BY_KEY = {s.key: s for s in STRATEGIES}


def for_account(account_id: str) -> Strategy:
    return _BY_ACCOUNT[account_id]


def by_key(key: str) -> Strategy:
    return _BY_KEY[key]


def best_group(book, since: str) -> tuple[Strategy, str]:
    """The X1-X4 group with the best average return over its last 20 trades (at least 5),
    and a short note on why. Before any has 5 trades, X1."""
    from zoneinfo import ZoneInfo
    et = ZoneInfo("America/New_York")
    scores = []
    for st in LEARNERS:
        trades = sorted((t for a in st.accounts for t in book.accounts[a].trades
                         if t.opened_at and t.opened_at.astimezone(et).date().isoformat() >= since),
                        key=lambda t: t.closed_at)[-20:]
        if len(trades) >= MIN_TRADES_TO_FOLLOW:
            avg = sum(t.pnl_pct for t in trades) / len(trades)
            wins = sum(t.pnl > 0 for t in trades) / len(trades)
            scores.append((avg, st, f"{st.key} leads: {avg:+.2%} avg over its last {len(trades)} trades, {wins:.0%} wins"))
    if not scores:
        return LEARNERS[0], f"no group has {MIN_TRADES_TO_FOLLOW} trades yet - using X1"
    _, st, why = max(scores, key=lambda s: s[0])
    return st, why


def wants(rule: str, sig: dict) -> str | None:
    """Why this buy rule would buy the coin described by `sig`, or None."""
    f = sig.get("fast")
    if not f:
        return None
    if rule == "momentum" and f["ret15"] >= 0.003 and f["close"] > f["ema12"]:
        return f"momentum: {f['ret15']:+.2%} in 15 min, above its 1h average"
    if rule == "dip" and f["rsi5"] < 30:
        return f"dip: 5-minute RSI {f['rsi5']:.0f}, {f['ret15']:+.2%} in 15 min"
    if rule == "breakout" and f["close"] > f["high60"]:
        return f"breakout: {f['close'] / f['high60'] - 1:+.2%} above its last-hour high"
    return None
