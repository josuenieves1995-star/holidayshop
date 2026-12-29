"""
Strategy experiment: the 60 accounts are split into groups, and each group trades
with different rules. The same buy signal can be taken by several groups at once,
so their results compare the rules directly. strategies.csv ranks the groups.

Round 6 (from Dec 2): built on the technical-analysis study. M1/M2 buy hard intraday dips,
new M5-M7 (A43-A60, taken from the penny batch) buy deep dips and big 5-day drops. Penny keeps
only Q0 (control) and Q1 (A31-A42): no indicator showed a penny edge.

Round 5 (from Nov 24): regular stocks and penny stocks get their own 30-account batches
(A01-A30 main bot, A31-A60 penny bot), each with five groups and its own control.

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
    qmargin_min: float | None = None  # penny: margin at least this (0 = BUY must be the model's top choice)
    after: int | None = None          # earliest entry, minutes after midnight ET (630 = 10:30)
    rsi5m_max: float | None = None    # main: 5-minute RSI today below this (sold off hard intraday)
    today_max: float | None = None    # main: move vs yesterday's close at most this (0 = not up today)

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
                and within("qmargin", self.qmargin_min, self.qmargin_max, strict_hi=True)
                and within("mins", lo=self.after)
                and within("rsi5m", hi=self.rsi5m_max, strict_hi=True)
                and within("today", hi=self.today_max))

    def describe(self) -> str:
        parts = []
        if self.d5_min is not None or self.d5_max is not None:
            lo = f"{self.d5_min:+.0%}" if self.d5_min is not None else "any"
            hi = f"{self.d5_max:+.0%}" if self.d5_max is not None else "any"
            parts.append(f"5-day move {lo} to {hi}")
        if self.rsi_max is not None:
            parts.append(f"RSI < {self.rsi_max:.0f}")
        if self.qmargin_min == 0:
            parts.append("penny model's top choice is BUY")
        if self.qmargin_max is not None:
            parts.append(f"penny model score margin < {self.qmargin_max}")
        if self.rsi5m_max is not None:
            parts.append(f"5-minute RSI < {self.rsi5m_max:.0f}")
        if self.today_max is not None:
            parts.append("not up today" if self.today_max == 0 else f"today's move <= {self.today_max:+.0%}")
        if self.after is not None:
            parts.append(f"after {self.after // 60}:{self.after % 60:02d} ET")
        return ", ".join(parts)


ANY = Entry()


@dataclass(frozen=True)
class Strategy:
    key: str
    name: str
    accounts: tuple                      # account ids in this group
    exits: dict                          # bot ("main"/"penny"/"news") -> Exits; a bot not listed doesn't use this group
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
        if "news" in self.exits:
            try:
                from news_agent import RULES
                if self.key in RULES:
                    extra.append("buys on " + RULES[self.key].describe())
            except Exception:
                pass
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

# Round 5 (from Nov 24): two separate 30-account batches.
#   A01-A30 regular stocks only (main bot), A31-A60 penny stocks only (penny bot).
# Each batch keeps a control group on the old rules (M0 / Q0) so improvements are measured.
WIDE_TARGET_MAIN = Exits(stop=0.03, target=0.08, hold_days=5)   # "let winners run" (account A10's pattern)
OVERSOLD_MAIN = Exits(stop=0.03, target=0.06, hold_days=3)

# Round 6 (from Dec 2), built on the technical-analysis study (analysis/README.md on the
# trading-data branch): large stocks won after hard intraday sell-offs (5-minute RSI < 29:
# 63% wins, +2.1%) and big 5-day drops (-13% to -19%: +3.5%), and lost when already up on the
# day (-2.2%). Penny stocks showed no edge in any indicator, so the penny batch shrinks to
# its control (Q0) and the near-buy test (Q1); A43-A60 move to large-stock dip groups.
DEEP_DIP = Entry(rsi5m_max=30, today_max=0.0)
DIP_SINCE = "2026-12-02"
NEWS_SINCE = "2026-12-14"
NEWS2_SINCE = "2026-12-21"
NEWS3_SINCE = "2026-12-30"
# Names of rules an account used to run, so its older trades keep their own label on the sheet:
# account -> [(first day of the next rules, old name)].
PAST_NAMES = {
    **{f"A{n}": [(NEWS3_SINCE, "News: bounce after bad news")] for n in range(81, 85)},
    **{f"A{n}": [(NEWS3_SINCE, "News: crash bounce, bad news")] for n in range(85, 88)},
    **{f"A{n}": [(NEWS3_SINCE, "News: crash bounce, any news")] for n in range(88, 91)},
}

STRATEGIES = [
    # ---- Regular stocks (main bot), A01-A30 + A43-A60 ----
    Strategy("M0", "Stocks control (old baseline)", _accts(1, 6),
             {"main": BASE_MAIN}, protected_only=False),
    Strategy("M1", "Stocks deep intraday dip", _accts(7, 12), {"main": P_MAIN}, DEEP_DIP, since=DIP_SINCE),
    Strategy("M2", "Stocks deep intraday dip, wide exits", _accts(13, 18), {"main": P_WIDE_MAIN}, DEEP_DIP,
             since=DIP_SINCE),
    Strategy("M3", "Stocks wide targets", _accts(19, 24), {"main": WIDE_TARGET_MAIN}, Entry(after=630)),
    Strategy("M4", "Stocks oversold", _accts(25, 30), {"main": OVERSOLD_MAIN}, Entry(rsi_max=35, after=630)),
    Strategy("M5", "Stocks deep dip, afternoon", _accts(43, 48), {"main": OVERSOLD_MAIN},
             Entry(rsi5m_max=30, today_max=0.0, after=840), since=DIP_SINCE),
    Strategy("M6", "Stocks big 5-day drop", _accts(49, 54), {"main": OVERSOLD_MAIN},
             Entry(d5_min=-0.20, d5_max=-0.12, today_max=0.0), since=DIP_SINCE),
    Strategy("M7", "Stocks big 5-day drop, wide exits", _accts(55, 60), {"main": WIDE_TARGET_MAIN},
             Entry(d5_min=-0.20, d5_max=-0.12, today_max=0.0), since=DIP_SINCE),
    # ---- Penny stocks (penny bot), A31-A42 ----
    Strategy("Q0", "Penny control (old baseline)", _accts(31, 36),
             {"penny": BASE_PENNY}, Entry(qmargin_min=0.0), protected_only=False),
    Strategy("Q1", "Penny pullback", _accts(37, 42), {"penny": P_PENNY}, PULLBACK, rl_sell=False),
    # ---- News (news agent, from Dec 15), A61-A84: buy on fresh headlines (rules in news_agent.py) ----
    Strategy("N1", "News: any good headline", _accts(61, 64), {"news": Exits(0.02, 0.03, 3)},
             protected_only=False, since=NEWS_SINCE),
    Strategy("N2", "News: earnings beat / raised guidance", _accts(65, 68), {"news": Exits(0.03, 0.06, 3)},
             protected_only=False, since=NEWS_SINCE),
    Strategy("N3", "News: analyst upgrade", _accts(69, 72), {"news": Exits(0.02, 0.04, 3)},
             protected_only=False, since=NEWS_SINCE),
    Strategy("N4", "News: deal or approval", _accts(73, 76), {"news": Exits(0.04, 0.10, 5)},
             protected_only=False, since=NEWS_SINCE),
    Strategy("N5", "News: strong news, price confirms", _accts(77, 80), {"news": Exits(0.02, 0.04, 2)},
             protected_only=False, since=NEWS_SINCE),
    # ---- News part 3 (from Dec 30), A81-A90: the bounce rules (N6-N8) lost live - Dec 15-29,
    # 18 trades, 17% wins, -$47 - while the rules that wait for the price to confirm good news
    # made money (N5 strong news + price up: 11 trades, 73% wins, +$15; N3 analyst upgrade +$8;
    # N10 overnight gap-up +$7). These accounts now test variants of those. ----
    Strategy("N11", "News: strong news, price confirms, wider exits", _accts(81, 84),
             {"news": Exits(0.03, 0.06, 3)}, protected_only=False, since=NEWS3_SINCE),
    Strategy("N12", "News: analyst upgrade, price confirms", _accts(85, 87),
             {"news": Exits(0.02, 0.04, 3)}, protected_only=False, since=NEWS3_SINCE),
    Strategy("N13", "News: overnight good news, gap up 3-15%, held up to 2 days", _accts(88, 90),
             {"news": Exits(0.03, 0.06, 2)}, protected_only=False, since=NEWS3_SINCE),
    Strategy("N9", "News: overnight gap up 8%+", _accts(91, 93), {"news": Exits(0.08, 1.00, 0)},
             protected_only=False, since=NEWS2_SINCE),
    Strategy("N10", "News: overnight good news, gap up 3-15%", _accts(94, 96), {"news": Exits(0.03, 0.06, 0)},
             protected_only=False, since=NEWS2_SINCE),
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
                  "qmargin_max": e.qmargin_max, "qmargin_min": e.qmargin_min, "after": e.after,
                  "rsi5m_max": e.rsi5m_max, "today_max": e.today_max},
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


def name_at(account_id: str, day: str) -> str:
    """The rules' name an account was running on `day` (YYYY-MM-DD)."""
    for until, old in PAST_NAMES.get(account_id, []):
        if day < until:
            return old
    return for_account(account_id).name


def for_account(account_id: str) -> Strategy:
    return _BY_ACCOUNT.get(account_id, STRATEGIES[0])


def by_key(key: str) -> Strategy:
    return _BY_KEY[key]
