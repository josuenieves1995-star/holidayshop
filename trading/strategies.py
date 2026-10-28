"""
Strategy experiment: the 30 accounts are split into groups, and each group trades
with different rules. The same buy signal can be taken by several groups at once,
so their results compare the rules directly. strategies.csv ranks the groups.

To try a new idea, change a group's rules here (and bump STRATEGY_START in config.py
so the ranking only counts trades made under the new rules).
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Exits:
    stop: float      # sell at this loss, e.g. 0.02 = -2%
    target: float    # sell at this gain
    hold_days: int   # sell after this many trading days; 0 = sell before the close the same day


@dataclass(frozen=True)
class Strategy:
    key: str
    name: str
    accounts: tuple                      # account ids in this group
    exits: dict                          # bot ("main"/"penny") -> Exits; a bot not listed doesn't use this group
    rl_sell: bool = True                 # penny: also sell when its model says SELL
    rsi_max: float | None = None         # only buy when RSI is below this (oversold)
    per_bot: dict = field(default_factory=dict)  # bot -> max accounts it may use in this group

    @property
    def bots(self) -> tuple:
        return tuple(self.exits)

    def describe(self) -> str:
        parts = []
        for bot, e in self.exits.items():
            hold = "same day" if e.hold_days == 0 else f"{e.hold_days}d"
            parts.append(f"{bot}: -{e.stop:.1%}/+{e.target:.1%}/{hold}")
        extra = []
        if self.rsi_max is not None:
            extra.append(f"buys only if RSI < {self.rsi_max:.0f}")
        if "penny" in self.exits:
            extra.append("penny model can sell" if self.rl_sell else "penny model can't sell")
        return "; ".join(parts) + (" | " + ", ".join(extra) if extra else "")

    def cap(self, bot: str) -> int:
        return self.per_bot.get(bot, len(self.accounts))

    def accepts(self, bot: str, rsi: float | None) -> bool:
        if bot not in self.exits:
            return False
        if self.rsi_max is not None and (rsi is None or rsi >= self.rsi_max):
            return False
        return True


def _accts(first: int, last: int) -> tuple:
    return tuple(f"A{i:02d}" for i in range(first, last + 1))


BASE_MAIN = Exits(stop=0.02, target=0.03, hold_days=3)
BASE_PENNY = Exits(stop=0.03, target=0.05, hold_days=2)
SPLIT = {"main": 3, "penny": 3}   # groups shared by both bots: 3 accounts each

STRATEGIES = [
    Strategy("S1", "Baseline", _accts(1, 6),
             {"main": BASE_MAIN, "penny": BASE_PENNY}, per_bot=SPLIT),
    Strategy("S2", "Wide exits", _accts(7, 12),
             {"main": Exits(0.04, 0.08, 5), "penny": Exits(0.06, 0.10, 5)}, per_bot=SPLIT),
    Strategy("S3", "Quick scalps", _accts(13, 18),
             {"main": Exits(0.01, 0.015, 0), "penny": Exits(0.015, 0.025, 0)}, per_bot=SPLIT),
    Strategy("S4", "Oversold only", _accts(19, 24),
             {"main": BASE_MAIN, "penny": BASE_PENNY}, rsi_max=35, per_bot=SPLIT),
    Strategy("S5", "Penny, no model sell", _accts(25, 30),
             {"penny": BASE_PENNY}, rl_sell=False),
]

_BY_ACCOUNT = {a: s for s in STRATEGIES for a in s.accounts}
_BY_KEY = {s.key: s for s in STRATEGIES}


def for_account(account_id: str) -> Strategy:
    return _BY_ACCOUNT.get(account_id, STRATEGIES[0])


def by_key(key: str) -> Strategy:
    return _BY_KEY[key]
