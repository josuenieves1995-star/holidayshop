"""
Strategy experiment: the accounts are split into groups, and each group trades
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
    hold_minutes: int = 0  # fast trades: sell after this many minutes (0 = not a fast trade)


@dataclass(frozen=True)
class Strategy:
    key: str
    name: str
    accounts: tuple                      # account ids in this group
    exits: dict                          # bot ("main"/"penny") -> Exits; a bot not listed doesn't use this group
    rl_sell: bool = True                 # penny: also sell when its model says SELL
    rsi_max: float | None = None         # only buy when RSI is below this (oversold)
    per_bot: dict = field(default_factory=dict)  # bot -> max accounts it may use in this group
    style: str = "experiment"            # "experiment", "swing" or "fast"
    signal: str = ""                     # fast groups: which intraday signal they trade (see fast.py)

    @property
    def bots(self) -> tuple:
        return tuple(self.exits)

    def describe(self) -> str:
        parts = []
        for bot, e in self.exits.items():
            hold = (f"{e.hold_minutes} min" if e.hold_minutes else
                    "same day" if e.hold_days == 0 else f"{e.hold_days}d")
            parts.append(f"{bot}: -{e.stop:.1%}/+{e.target:.1%}/{hold}")
        extra = []
        if self.signal:
            extra.append(FAST_SIGNALS.get(self.signal, self.signal))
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

    # ---- Swing trading: hold for days, wide exits (A31-A45) ----
    Strategy("W1", "Swing trend", _accts(31, 35),
             {"main": Exits(0.05, 0.10, 10)}, style="swing"),
    Strategy("W2", "Swing pullback", _accts(36, 40),
             {"main": Exits(0.05, 0.08, 10)}, rsi_max=35, style="swing"),
    Strategy("W3", "Swing penny", _accts(41, 45),
             {"penny": Exits(0.08, 0.15, 7)}, rl_sell=False, style="swing"),

    # ---- Fast trading: in and out within an hour (A46-A60), see fast.py ----
    # Buys use Alpaca bracket orders, so Alpaca sells at the target or stop within seconds.
    Strategy("F1", "Fast momentum", _accts(46, 50),
             {"fast": Exits(0.004, 0.006, 0, hold_minutes=60)}, style="fast", signal="momentum"),
    Strategy("F2", "Fast dip bounce", _accts(51, 55),
             {"fast": Exits(0.004, 0.006, 0, hold_minutes=60)}, style="fast", signal="dip"),
    Strategy("F3", "Fast penny momentum", _accts(56, 60),
             {"fast": Exits(0.015, 0.02, 0, hold_minutes=60)}, style="fast", signal="penny_momentum"),
]

FAST_SIGNALS = {
    "momentum": "buys big stocks above today's VWAP that rose 0.3%+ in the last 15 min",
    "dip": "buys big stocks whose 5-minute RSI dropped below 30",
    "penny_momentum": "buys penny stocks up 1%+ in the last 15 min on above-average volume",
}

_BY_ACCOUNT = {a: s for s in STRATEGIES for a in s.accounts}
_BY_KEY = {s.key: s for s in STRATEGIES}


def for_account(account_id: str) -> Strategy:
    return _BY_ACCOUNT.get(account_id, STRATEGIES[0])


def by_key(key: str) -> Strategy:
    return _BY_KEY[key]
