"""
Strategy experiment: the 30 accounts are split into groups, and each group trades
with different rules. The same buy signal can be taken by several groups at once,
so their results compare the rules directly. strategies.csv ranks the groups.

Round 4 (from Nov 13): P1-P4 hold at most 3 trading days (was 10): penny stops at Alpaca
were losing -7% to -10% on overnight gaps. The main bot gets cheaper stocks to buy.

Round 3 (from Nov 9): same groups, but P1-P4 only buy when Alpaca can hold the stop loss
and take profit, exit only on those (10-day safety limit), and the penny model can't sell.

Round 2 (from Nov 6): built on the first 300 trades. Winners were pullbacks (5-day
move -12% to -3%) bought after 10:30 AM, and for penny stocks, buys the model was
only mildly sure of. Quick scalps lost in every setting and were dropped. C0 keeps
the old baseline rules as a control, so any improvement shows up against it.

To try a new idea, change a group's rules here (and bump STRATEGY_START in config.py
so the ranking only counts trades made under the new rules).
"""
import json
import os
from dataclasses import dataclass, field, replace
from datetime import datetime
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Exits:
    stop: float      # sell at this loss, e.g. 0.02 = -2%
    target: float    # sell at this gain
    hold_days: int   # sell after this many trading days; 0 = sell before the close the same day


@dataclass(frozen=True)
class Entry:
    """Buy filters. None = no limit. Moves are fractions (-0.03 = -3%)."""
    d5_min: float | None = None       # 5-day move at least this
    d5_max: float | None = None       # 5-day move at most this
    rsi_max: float | None = None      # RSI below this
    qmargin_max: float | None = None  # penny: model's BUY margin below this (less sure = better so far)
    after: int | None = None          # earliest entry, minutes after midnight ET (630 = 10:30)

    def ok(self, info: dict) -> bool:
        def within(key, lo=None, hi=None, strict_hi=False):
            v = info.get(key)
            if lo is None and hi is None:
                return True
            if v is None:
                return False
            if lo is not None and v < lo:
                return False
            if hi is not None and (v >= hi if strict_hi else v > hi):
                return False
            return True
        return (within("d5", self.d5_min, self.d5_max)
                and within("rsi", hi=self.rsi_max, strict_hi=True)
                and within("qmargin", hi=self.qmargin_max, strict_hi=True)
                and within("mins", lo=self.after))

    def describe(self) -> str:
        parts = []
        if self.d5_min is not None or self.d5_max is not None:
            lo = f"{self.d5_min:+.0%}" if self.d5_min is not None else "any"
            hi = f"{self.d5_max:+.0%}" if self.d5_max is not None else "any"
            parts.append(f"5-day move {lo} to {hi}")
        if self.rsi_max is not None:
            parts.append(f"RSI < {self.rsi_max:.0f}")
        if self.qmargin_max is not None:
            parts.append(f"penny model score margin < {self.qmargin_max}")
        if self.after is not None:
            parts.append(f"after {self.after // 60}:{self.after % 60:02d} ET")
        return ", ".join(parts)


ANY = Entry()


@dataclass(frozen=True)
class Strategy:
    key: str
    name: str
    accounts: tuple                      # account ids in this group
    exits: dict                          # bot ("main"/"penny") -> Exits; a bot not listed doesn't use this group
    entry: Entry = ANY                   # buy filters
    rl_sell: bool = True                 # penny: also sell when its model says SELL
    per_bot: dict = field(default_factory=dict)  # bot -> max accounts it may use in this group
    protected_only: bool = True          # only buy when Alpaca can hold the stop + target (whole shares)
    since: str = ""                      # date these rules started (ranking counts trades from here)

    @property
    def bots(self) -> tuple:
        return tuple(self.exits)

    def describe(self) -> str:
        parts = []
        for bot, e in self.exits.items():
            hold = "same day" if e.hold_days == 0 else f"{e.hold_days}d"
            parts.append(f"{bot}: -{e.stop:.1%}/+{e.target:.1%}/{hold}")
        extra = []
        if self.entry.describe():
            extra.append("buys only if " + self.entry.describe())
        if "penny" in self.exits:
            extra.append("penny model can sell" if self.rl_sell else "penny model can't sell")
        if self.protected_only:
            extra.append("stop + target held at Alpaca")
        return "; ".join(parts) + (" | " + ", ".join(extra) if extra else "")

    def cap(self, bot: str) -> int:
        return self.per_bot.get(bot, len(self.accounts))

    def accepts(self, bot: str, info: dict) -> bool:
        """info: rsi (0-100), d5 (5-day move, fraction), qmargin (penny), mins (ET minutes now)."""
        return bot in self.exits and self.entry.ok(info)


def _accts(first: int, last: int) -> tuple:
    return tuple(f"A{i:02d}" for i in range(first, last + 1))


BASE_MAIN = Exits(stop=0.02, target=0.03, hold_days=3)
BASE_PENNY = Exits(stop=0.03, target=0.05, hold_days=2)
WIDE_MAIN = Exits(stop=0.04, target=0.08, hold_days=5)
WIDE_PENNY = Exits(stop=0.06, target=0.10, hold_days=5)

# P groups exit on their stop or target, held at Alpaca, or after 3 trading days (round 4
# from Nov 13; round 3's 10-day holds lost too much to overnight gaps).
SAFETY_DAYS = 3   # was 10 (round 3); long holds took overnight gaps of -7% to -10% on penny stops
P_MAIN = Exits(stop=0.02, target=0.03, hold_days=SAFETY_DAYS)
P_PENNY = Exits(stop=0.03, target=0.05, hold_days=SAFETY_DAYS)
P_WIDE_MAIN = Exits(stop=0.04, target=0.08, hold_days=SAFETY_DAYS)
P_WIDE_PENNY = Exits(stop=0.06, target=0.10, hold_days=SAFETY_DAYS)
SPLIT = {"main": 3, "penny": 3}   # groups shared by both bots: 3 accounts each

PULLBACK = Entry(d5_min=-0.12, d5_max=-0.03, after=630)

STRATEGIES = [
    Strategy("C0", "Control (old baseline)", _accts(1, 6),
             {"main": BASE_MAIN, "penny": BASE_PENNY}, per_bot=SPLIT, protected_only=False),
    Strategy("P1", "Pullback", _accts(7, 12),
             {"main": P_MAIN, "penny": P_PENNY}, PULLBACK, rl_sell=False, per_bot=SPLIT),
    Strategy("P2", "Pullback, wide exits", _accts(13, 18),
             {"main": P_WIDE_MAIN, "penny": P_WIDE_PENNY}, PULLBACK, rl_sell=False, per_bot=SPLIT),
    Strategy("P3", "Penny pullback, low score", _accts(19, 24),
             {"penny": P_WIDE_PENNY}, Entry(d5_min=-0.12, d5_max=-0.03, qmargin_max=0.3, after=630),
             rl_sell=False),
    Strategy("P4", "Penny low score, no extremes", _accts(25, 30),
             {"penny": P_PENNY}, Entry(d5_min=-0.20, d5_max=0.05, qmargin_max=0.3, after=630),
             rl_sell=False),
]

# ---- Promoted rules (see evolution.py) ------------------------------------------------
# When a group earns it, the weakest group copies the best one's rules with one tweak.
# Those rules live in state/evolution.json (saved on the trading-data branch) and replace
# the group's rules here.
EVOLUTION_PATH = os.path.join(os.getenv("TRADING_STATE_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "state")),
                              "evolution.json")


def to_dict(st: Strategy) -> dict:
    e = st.entry
    return {
        "name": st.name,
        "exits": {b: [x.stop, x.target, x.hold_days] for b, x in st.exits.items()},
        "entry": {"d5_min": e.d5_min, "d5_max": e.d5_max, "rsi_max": e.rsi_max,
                  "qmargin_max": e.qmargin_max, "after": e.after},
        "rl_sell": st.rl_sell, "per_bot": dict(st.per_bot), "protected_only": st.protected_only,
        "since": st.since,
    }


def from_dict(base: Strategy, d: dict) -> Strategy:
    return replace(
        base, name=d["name"],
        exits={b: Exits(*v) for b, v in d["exits"].items()},
        entry=Entry(**d["entry"]), rl_sell=d["rl_sell"], per_bot=dict(d.get("per_bot") or {}),
        protected_only=d.get("protected_only", True), since=d.get("since", ""),
    )


def load_evolution() -> dict:
    try:
        with open(EVOLUTION_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"groups": {}, "history": []}


def _apply_evolution(strats: list) -> list:
    groups = load_evolution().get("groups", {})
    out = []
    for st in strats:
        try:
            out.append(from_dict(st, groups[st.key]) if st.key in groups else st)
        except Exception as e:  # a bad file never stops trading
            print(f"(ignoring promoted rules for {st.key}: {e})")
            out.append(st)
    return out


STRATEGIES = _apply_evolution(STRATEGIES)

_BY_ACCOUNT = {a: s for s in STRATEGIES for a in s.accounts}
_BY_KEY = {s.key: s for s in STRATEGIES}


def et_minutes() -> int:
    """Minutes after midnight, New York time."""
    n = datetime.now(ZoneInfo("America/New_York"))
    return n.hour * 60 + n.minute


def for_account(account_id: str) -> Strategy:
    return _BY_ACCOUNT.get(account_id, STRATEGIES[0])


def by_key(key: str) -> Strategy:
    return _BY_KEY[key]
