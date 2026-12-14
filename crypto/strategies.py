"""
Crypto scalping experiment: 30 separate $100 accounts, each with its own buy trigger
and its own take profit / stop loss, so every account is its own test.

- C01-C08 momentum: buy when a coin is up at least X% in 15 minutes (5-minute bars)
- C09-C16 dip: buy when the 5-minute RSI drops below X
- C17-C24 breakout: buy when price breaks X% above its last-hour high
- C25-C30 followers: C25 copies the account with the best average return so far,
  C26 the second best, and so on (an account needs 3 finished plays to be copied)

Added Dec 2 (stops are now checked every 30 seconds, not hourly):
- C31-C46 coin specialists: each trades only DOT, LTC, AVAX or (from Dec 12) AVAX+DOT (the coins winning
  88-97% of plays), with a dip or momentum trigger and a small or big exit
- C47-C54 (from Dec 9): momentum 0.15% specialists on DOT/LTC/AVAX/AVAX+DOT (BCH until Dec 12), +1.0% or +1.5% / -2.0%
  (the tight-stop test that used these accounts lost in every period: -1.0% / -1.5% stops,
  even watched every 30 seconds)
- C73-C84 news (from Dec 14): buy on a fresh good story about the coin (C73-C76), about the
  crypto market (C77-C80) or a strong market story with 2+ good signals (C81-C84); see news.py
- C61-C72 strength (added Dec 2, from the technical-analysis study): buy only a coin within
  1.5% / 2.5% / 4% of its 24-hour high, with its hourly trend rising, hourly RSI above 50 and
  BTC not falling 1.3%+ in 24 hours. Past trades in that setup won 88-94%; dip setups 68-71%.
- C55-C60 win-rate followers: copy the accounts with the best WIN RATE (C25-C30 copy the
  best average return), to see which ranking picks better rules to copy

Each family pairs 4 trigger levels with a small and a big take profit / stop. The take
profit is placed at Alpaca right after the buy, so it fills the moment the price gets
there; the stop is checked every cycle (~30 seconds). Targets and stops are after the 0.25% fee
per buy and per sell. A 24-hour limit only frees an account that got stuck.

To try new levels, edit the lists below and move STRATEGY_START in config.py forward.
"""
from dataclasses import dataclass
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
MIN_PLAYS_TO_COPY = 3


@dataclass(frozen=True)
class Strategy:
    key: str             # short id used in order tags, e.g. "M01" (no dashes)
    name: str
    accounts: tuple      # the one account that trades it
    rule: str            # "momentum", "dip", "breakout" or "follow"
    level: float         # trigger level for the rule (follow: rank to copy, 1 = best)
    stop: float = 0.0    # sell at this loss (after fees)
    target: float = 0.0  # sell at this gain (after fees)
    hold_hours: float = 24   # safety limit only
    guard: str = "tp"    # which exit waits at Alpaca: "tp" (take profit) or "stop" (stop loss);
                         # the bot checks the other one every cycle
    coins: tuple = ()    # only these coins (empty = any coin in the universe)
    rank_by: str = "avg" # followers: copy by best average return ("avg") or best win rate ("wins")

    @property
    def account(self) -> str:
        return self.accounts[0]

    def trigger(self) -> str:
        only = f" (only {', '.join(c.split('/')[0] for c in self.coins)})" if self.coins else ""
        return self._trigger() + only

    def _trigger(self) -> str:
        if self.rule == "momentum":
            return f"up {self.level:.2%}+ in 15 min, above its 1h average"
        if self.rule == "dip":
            return f"5-minute RSI below {self.level:.0f}"
        if self.rule == "breakout":
            return f"{self.level:.1%}+ above its last-hour high"
        if self.rule == "strength":
            return (f"within {self.level:.1%} of its 24h high, hourly trend rising, hourly RSI > 50, "
                    f"BTC not down 1.3%+ in 24h")
        if self.rule == "news":
            return f"a good news story about the coin in the last 30 min (score {self.level:.0f}+)"
        if self.rule == "mnews":
            return (f"a good crypto-market story (Bitcoin/Ether/crypto) in the last 30 min (score "
                    f"{self.level:.0f}+, no bad market story) - buys the coin rising most (up to 0.5% in 15 min)")
        how = "win rate" if self.rank_by == "wins" else "average return"
        return f"copies the #{self.level:.0f} best account by {how}"

    def describe(self) -> str:
        if self.rule == "follow":
            return f"{self.trigger()} (its trigger, take profit and stop)"
        held = "take profit waits at Alpaca" if self.guard == "tp" else "stop loss waits at Alpaca"
        return (f"buys when {self.trigger()}; take profit +{self.target:.1%}, stop -{self.stop:.1%} "
                f"(after fees); {held}")


# Round 4 (from Nov 13): every account keeps its take profit waiting at Alpaca. Round 3 showed a
# stop order at Alpaca with a -0.8%..-1.5% after-fee stop (only ~0.3%-1% below the buy price)
# caught normal noise: 85 plays, 0 wins. So stops are wider now, and stop width is the test.
EXIT_PAIRS = [(0.008, 0.020), (0.008, 0.030), (0.015, 0.025), (0.015, 0.040)]   # (target, stop)


def _family(rule: str, first: int, levels: list, label) -> list:
    """Every trigger level x exit pair; the take profit waits at Alpaca, the stop is checked every cycle."""
    out, n = [], first
    for target, stop in EXIT_PAIRS:
        for lv in levels:
            out.append(Strategy(f"{rule[0].upper()}{n:02d}", f"{label(lv)} · +{target:.1%}/-{stop:.1%}",
                                (f"C{n:02d}",), rule, lv, stop, target, guard="tp"))
            n += 1
    return out


# BCH dropped Dec 12 (the only losing coin Dec 6-12: 207 trades, 69% wins). Its specialist
# accounts (C43-C46, C53-C54) now trade AVAX and DOT together, the two best coins that week
# (AVAX +$93, DOT +$74), under new keys (P..) so their record starts fresh.
_LANES = (("DOT", ("DOT/USD",), "S"), ("LTC", ("LTC/USD",), "S"), ("AVAX", ("AVAX/USD",), "S"),
          ("AVAX+DOT", ("AVAX/USD", "DOT/USD"), "P"))
_BCH_LANE = ("BCH", ("BCH/USD",), "S")


def _specialists(first: int, lanes=_LANES) -> list:
    """C31-C46: one coin (or coin pair) each, dip RSI<35 or momentum 0.15%, small or big exit."""
    out, n = [], first
    for c, coins, prefix in lanes:
        for rule, lv, label in (("dip", 35, "Dip RSI<35"), ("momentum", 0.0015, "Momentum 0.15%")):
            for target, stop in ((0.008, 0.020), (0.015, 0.025)):
                out.append(Strategy(f"{prefix}{n:02d}", f"{c} only · {label} · +{target:.1%}/-{stop:.1%}",
                                    (f"C{n:02d}",), rule, lv, stop, target, coins=coins))
                n += 1
    return out


def _momentum_specialists(first: int, lanes=_LANES) -> list:
    """C47-C54 (from Dec 9, replacing the tight-stop test, 57% wins and losing in every period):
    one coin (or pair) each, momentum 0.15% - the best specialist rule (Dec 2-8 every momentum
    specialist on DOT/AVAX/BCH made money) - with two new exits next to the winning ones."""
    out, n = [], first
    for c, coins, prefix in lanes:
        for target, stop in ((0.010, 0.020), (0.015, 0.020)):
            out.append(Strategy(f"{prefix}{n:02d}", f"{c} only · Momentum 0.15% · +{target:.1%}/-{stop:.1%}",
                                (f"C{n:02d}",), "momentum", 0.0015, stop, target, coins=coins))
            n += 1
    return out


def _tight(first: int) -> list:
    """C47-C54: tight stops, now that stops are checked every 30 seconds."""
    out, n = [], first
    for target, stop in ((0.008, 0.010), (0.015, 0.015)):
        for rule, lv, label in (("dip", 30, "Dip RSI<30"), ("dip", 35, "Dip RSI<35"),
                                ("momentum", 0.0015, "Momentum 0.15%"), ("momentum", 0.003, "Momentum 0.30%")):
            out.append(Strategy(f"T{n:02d}", f"{label} · +{target:.1%}/-{stop:.1%} tight",
                                (f"C{n:02d}",), rule, lv, stop, target))
            n += 1
    return out


STRATEGIES = (
    _family("momentum", 1, [0.0015, 0.003], lambda v: f"Momentum {v:.2%}")
    + _family("dip", 9, [25, 30, 35, 40], lambda v: f"Dip RSI<{v:.0f}")
    + [Strategy(f"F{n:02d}", f"Follow #{rank} best", (f"C{n:02d}",), "follow", rank)
       for rank, n in enumerate(range(25, 31), start=1)]
    + _specialists(31)
    + _momentum_specialists(47)
    + [Strategy(f"F{n:02d}", f"Follow #{rank} best win rate", (f"C{n:02d}",), "follow", rank, rank_by="wins")
       for rank, n in enumerate(range(55, 61), start=1)]
    + _family("strength", 61, [0.015, 0.025, 0.04], lambda v: f"Strength (within {v:.1%} of 24h high)")
    # C73-C84 (from Dec 14): news. Coin news (C73-C76), market news (C77-C80), strong market
    # news with 2+ good signals (C81-C84), each with the four exit pairs.
    + _family("news", 73, [1], lambda v: "Coin news")
    + _family("mnews", 77, [1], lambda v: "Market news")
    + _family("mnews", 81, [2], lambda v: "Strong market news")
)

TRADERS = [s for s in STRATEGIES if s.rule != "follow"]
_BY_ACCOUNT = {s.account: s for s in STRATEGIES}
# Retired rules stay findable by key so their past trades still read correctly.
RETIRED = (_tight(47)   # T47-T54, replaced Dec 9
           + _specialists(43, (_BCH_LANE,)) + _momentum_specialists(53, (_BCH_LANE,))[:2])   # BCH, Dec 12
_BY_KEY = {s.key: s for s in RETIRED + list(STRATEGIES)}


def for_account(account_id: str) -> Strategy:
    return _BY_ACCOUNT[account_id]


def by_key(key: str) -> Strategy | None:
    return _BY_KEY.get(key)


def for_holding(h) -> Strategy:
    """The rules an open trade follows: a follower keeps the rules it copied when it bought."""
    copied = by_key(getattr(h, "key", None) or "")
    return copied if copied and copied.rule != "follow" else for_account(h.account)


def _plays(book, st: Strategy, since: str) -> list:
    return [t for t in book.accounts[st.account].trades
            if t.opened_at and t.opened_at.astimezone(ET).date().isoformat() >= since]


def ranked(book, since: str) -> list:
    """(avg return, win rate, plays, strategy) for accounts with 3+ plays, best first."""
    out = []
    for st in TRADERS:
        plays = _plays(book, st, since)[-20:]
        if len(plays) >= MIN_PLAYS_TO_COPY:
            out.append((sum(t.pnl_pct for t in plays) / len(plays),
                        sum(t.pnl > 0 for t in plays) / len(plays), len(plays), st))
    return sorted(out, key=lambda r: r[0], reverse=True)


DEFAULT_COPIES = ["D10", "D14", "M03", "D18", "M05", "D22"]   # until enough plays exist


def copy_target(follower: Strategy, ranking: list) -> tuple[Strategy, str]:
    """Which account's rules a follower uses now, and why."""
    rank = int(follower.level)
    if follower.rank_by == "wins":
        ranking = sorted(ranking, key=lambda r: (r[1], r[0]), reverse=True)
    if len(ranking) >= rank:
        avg, wins, n, st = ranking[rank - 1]
        by = "win rate" if follower.rank_by == "wins" else "average"
        return st, (f"copying {st.account} ({st.name}): #{rank} best by {by}, {avg:+.2%} avg over {n} plays, "
                    f"{wins:.0%} wins")
    st = by_key(DEFAULT_COPIES[rank - 1])
    return st, f"copying {st.account} ({st.name}) until accounts have {MIN_PLAYS_TO_COPY}+ plays"


def wants(st: Strategy, sig: dict) -> str | None:
    """Why this account's trigger would buy the coin described by `sig`, or None."""
    f = sig.get("fast")
    if not f:
        return None
    if st.rule == "momentum" and st.level <= f["ret15"] <= MOMENTUM_MAX and f["close"] > f["ema12"]:
        return (f"momentum: {f['ret15']:+.2%} in 15 min (trigger {st.level:.2%}, skipped above "
                f"{MOMENTUM_MAX:.1%}), above its 1h average")
    if st.rule == "dip" and f["rsi5"] < st.level:
        return f"dip: 5-minute RSI {f['rsi5']:.0f} (trigger <{st.level:.0f}), {f['ret15']:+.2%} in 15 min"
    if st.rule == "strength":
        t, btc = sig.get("trend") or {}, sig.get("btc24")
        if (t and t["below_high24"] >= -st.level and t["ema20_1h_slope"] > 0 and t["rsi_1h"] > 50
                and (btc is None or btc > -0.013)):
            btc_txt = f"BTC {btc:+.1%} in 24h" if btc is not None else "BTC n/a"
            return (f"strength: {t['below_high24']:+.2%} from its 24h high (trigger within {st.level:.1%}), "
                    f"hourly RSI {t['rsi_1h']:.0f}, hourly trend {t['ema20_1h_slope']:+.2%}, {btc_txt}")
        return None
    if st.rule == "news":
        a = sig.get("news")
        if a and a.read.score >= st.level:
            return f"news: {a.short()} - {a.explain()}, {a.age_min():.0f} min old"
        return None
    if st.rule == "mnews":
        a = sig.get("mnews")
        if a and a.read.score >= st.level and 0 <= f["ret15"] <= MOMENTUM_MAX:
            return (f"market news: {a.short()} - {a.explain()}, {a.age_min():.0f} min old; "
                    f"coin {f['ret15']:+.2%} in 15 min")
        return None
    if st.rule == "breakout" and f["close"] > f["high60"] * (1 + st.level):
        return f"breakout: {f['close'] / f['high60'] - 1:+.2%} above its last-hour high (trigger {st.level:.1%})"
    return None


def _score(rule: str, f: dict, t: dict | None = None) -> float:
    """How close a coin is to this rule's trigger (higher = closer)."""
    if rule == "momentum":
        return f["ret15"]
    if rule == "dip":
        return -f["rsi5"]
    if rule == "strength":
        return (t or {}).get("below_high24", -1.0)
    if rule in ("news", "mnews"):
        return f["ret15"]
    return f["close"] / f["high60"] - 1   # breakout


# Market filter (Dec 3, extended Dec 4): no new buys while Bitcoin is falling. Over 1,572 trades
# on the six coins (Nov 12 - Dec 1), buys made with BTC down more than 1% in 24h won 66% and lost
# $241 in total. On Dec 4 the filter switched off after ~26h because the 24h window rolled past
# the crash, buying resumed while prices kept sliding and lost ~$140 in 3 hours - so once it
# trips it now stays on for at least 6 hours, and after that until BTC is above where it was
# 24 hours earlier.
BTC_24H_FLOOR = -0.01   # same as signals.BTC_DROP
BTC_1H_FLOOR = -0.01
MIN_PAUSE_HOURS = 6
# Momentum buys right after a big jump lost (Nov 23 - Dec 4): up to +0.3% in 15 min won 83%
# (+$50); +0.3-0.8% won 69% (-$36); over +0.8% won 40% (-$58).
MOMENTUM_MAX = 0.005


def market_falling(sigs: dict) -> str | None:
    """Why the whole market is too weak to buy right now, or None."""
    s = next((s for s in sigs.values() if s.get("btc24") is not None or s.get("btc1h") is not None), {})
    b24, b1h, drop_h = s.get("btc24"), s.get("btc1h"), s.get("btc_drop_h")
    if b24 is not None and b24 < BTC_24H_FLOOR:
        return f"BTC {b24:+.1%} in 24h (no buys below {BTC_24H_FLOOR:.0%})"
    if b1h is not None and b1h < BTC_1H_FLOOR:
        return f"BTC {b1h:+.1%} in the last hour (no buys below {BTC_1H_FLOOR:.0%})"
    if drop_h is not None and drop_h < MIN_PAUSE_HOURS:
        return (f"BTC was down more than {-BTC_24H_FLOOR:.0%} in 24h {drop_h:.1f}h ago "
                f"(pause lasts at least {MIN_PAUSE_HOURS}h)")
    if drop_h is not None and b24 is not None and b24 <= 0:
        return (f"BTC was down more than {-BTC_24H_FLOOR:.0%} in 24h {drop_h:.0f}h ago and is still "
                f"{b24:+.1%} vs 24h ago (buys resume once it's above)")
    return None


def choose(st: Strategy, sigs: dict, taken: set) -> tuple[str | None, str]:
    """The coin this account buys now, and why: a coin that meets its trigger, or none
    (no buys without a signal since Dec 4, none at all while the market filter is on). Coins already
    picked by the same rule this run are skipped when there's another choice, so accounts
    spread across coins instead of all making the same trade."""
    if market_falling(sigs):
        return None, ""
    cands = sorted(((_score(st.rule, s["fast"], s.get("trend")), sym, s) for sym, s in sigs.items()
                    if s.get("fast") and (not st.coins or sym in st.coins)),
                   key=lambda c: c[0], reverse=True)
    if not cands:
        return None, ""
    met = [c for c in cands if wants(st, c[2])]
    # No signal, no buy (Dec 4): "closest coin" buys by Dip accounts won 16% and lost $187 in
    # the Dec 3-4 drop.
    if not met:
        return None, ""
    pick = next((c for c in met if c[1] not in taken), met[0])
    return pick[1], f"trigger met - {wants(st, pick[2])}"
