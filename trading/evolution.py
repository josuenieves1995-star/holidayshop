"""
Build on the winning strategies automatically.

Once a week (Monday's morning prep), separately for each batch (regular stocks M0-M7,
penny stocks Q0-Q1): if the batch's best group has enough finished trades and beats its
control group (M0 / Q0, the old rules), the batch's weakest group copies the best group's
rules with ONE tweak, so each promotion also tests whether the winner can do better. The
changed group's ranking restarts that day. The controls never change, so the
improvement keeps being measured against the old rules.

The promoted rules are saved in state/evolution.json, which travels to the trading-data
branch with the spreadsheet and is loaded back at the start of every run.
"""
import json
from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import journal
import strategies
from config import STRATEGY_START
from strategies import Entry, Exits

ET = ZoneInfo("America/New_York")
MIN_TRADES_BEST = 30      # the winner needs this many finished trades under its current rules
MIN_TRADES_WORST = 15     # a group needs this many before it can be judged the weakest
MIN_DAYS_UNCHANGED = 14   # leave a group alone at least this long after its rules change
CONTROLS = ("M0", "Q0")   # regular-stock batch, penny-stock batch: each promotes within itself


def _tweak_exits(st, f_stop=1.0, f_target=1.0) -> dict:
    return {b: Exits(round(e.stop * f_stop, 4), round(e.target * f_target, 4), e.hold_days)
            for b, e in st.exits.items()}


# Each promotion tries the next tweak in this list.
TWEAKS = [
    ("take profit 1.5x higher (let winners run)",
     lambda st: replace(st, exits=_tweak_exits(st, f_target=1.5))),
    ("stop loss 25% tighter (cut losers sooner)",
     lambda st: replace(st, exits=_tweak_exits(st, f_stop=0.75))),
    ("only buys after 11:30 AM ET",
     lambda st: replace(st, entry=replace(st.entry, after=690))),
    ("narrower dip: 5-day move -10% to -4%",
     lambda st: replace(st, entry=replace(st.entry, d5_min=-0.10, d5_max=-0.04))),
    ("take profit 25% lower (bank gains sooner)",
     lambda st: replace(st, exits=_tweak_exits(st, f_target=0.75))),
]


def _start(st) -> str:
    return max(STRATEGY_START, st.since or "")


def group_stats(book, st) -> dict:
    """Finished trades under the group's current rules: count, win rate, average gain."""
    start = _start(st)
    trades = [t for a in st.accounts for t in book.accounts[a].trades
              if t.opened_at and t.opened_at.astimezone(ET).date().isoformat() >= start]
    n = len(trades)
    return {"n": n, "wins": sum(t.pnl > 0 for t in trades) / n if n else 0.0,
            "avg": sum(t.pnl_pct for t in trades) / n if n else 0.0, "start": start}


def _days_since(date_str: str, today) -> int:
    return (today - datetime.fromisoformat(date_str).date()).days if date_str else 10**6


def decide(book, today=None, control: str = "M0"):
    """What a promotion would do now within the control's batch (groups trading the same bot):
    (best, weakest, stats) or (None, None, reason)."""
    today = today or datetime.now(ET).date()
    stats = {st.key: group_stats(book, st) for st in strategies.STRATEGIES}
    ctrl = stats.get(control, {"n": 0, "avg": 0.0})
    ctrl_avg = ctrl["avg"] if ctrl["n"] >= 10 else 0.0
    bots = tuple(strategies.by_key(control).exits)
    pool = [st for st in strategies.STRATEGIES if st.key != control and tuple(st.exits) == bots]
    ready = [st for st in pool if stats[st.key]["n"] >= MIN_TRADES_BEST]
    if not ready:
        lead = max(pool, key=lambda s: stats[s.key]["n"])
        return None, None, (f"no group has {MIN_TRADES_BEST} trades yet under its current rules "
                            f"(most: {lead.key} with {stats[lead.key]['n']})")
    best = max(ready, key=lambda s: stats[s.key]["avg"])
    b = stats[best.key]
    if b["avg"] <= 0 or b["avg"] <= ctrl_avg:
        return None, None, (f"best group {best.key} ({b['avg']:+.2%} avg) doesn't beat the control "
                            f"({ctrl_avg:+.2%}) yet")
    judged = [st for st in pool if st is not best and stats[st.key]["n"] >= MIN_TRADES_WORST
              and _days_since(st.since, today) >= MIN_DAYS_UNCHANGED]
    if not judged:
        return None, None, f"no other group has {MIN_TRADES_WORST}+ trades and has been unchanged {MIN_DAYS_UNCHANGED}+ days"
    worst = min(judged, key=lambda s: stats[s.key]["avg"])
    if stats[worst.key]["avg"] >= b["avg"]:
        return None, None, "the other groups are doing as well as the best"
    return best, worst, stats


def _save(data: dict):
    with open(strategies.EVOLUTION_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def evolve(book, today=None, force: bool = False) -> str:
    """Run the weekly check; promote if earned. Returns what happened, in plain words."""
    today = today or datetime.now(ET).date()
    data = strategies.load_evolution()
    data.setdefault("groups", {})
    data.setdefault("history", [])
    last = data["history"][-1]["date"] if data["history"] else ""
    if not force and (today.weekday() != 0 or _days_since(last, today) < 6
                      or data.get("last_check") == today.isoformat()):
        return "not the weekly check (Mondays, once)"
    data["last_check"] = today.isoformat()

    msgs = []
    for control in CONTROLS:
        msgs.append(_promote(book, today, data, control))
    _save(data)
    return "\n\n".join(msgs)


def _promote(book, today, data, control) -> str:
    label = "Regular stocks" if control == "M0" else "Penny stocks"
    best, worst, stats = decide(book, today, control)
    if best is None:
        msg = f"🧬 **Weekly strategy check ({label})** - no promotion yet: {stats}."
        journal.post(msg)
        return msg

    n = len(data["history"])
    tweak_name, tweak = TWEAKS[n % len(TWEAKS)]
    gen = n + 2   # the starting rules are generation 1
    base_name = best.name.split(" v")[0]
    new = tweak(replace(best, key=worst.key, accounts=worst.accounts, per_bot={},
                        name=f"{base_name} v{gen} ({tweak_name.split(' (')[0]})", since=today.isoformat()))
    data["groups"][worst.key] = strategies.to_dict(new)
    b, w = stats[best.key], stats[worst.key]
    data["history"].append({
        "date": today.isoformat(), "best": best.key, "best_name": best.name,
        "best_avg": round(b["avg"], 4), "best_wins": round(b["wins"], 3), "best_trades": b["n"],
        "replaced": worst.key, "replaced_name": worst.name, "replaced_avg": round(w["avg"], 4),
        "replaced_trades": w["n"], "tweak": tweak_name, "new_name": new.name,
    })

    ctrl = stats.get(control, {"n": 0, "avg": 0.0})
    msg = (f"🧬 **Strategy promotion ({label}) - {today:%a %b %d}**\n"
           f"**Winner:** {best.key} {best.name}: {b['avg']:+.2%} avg over {b['n']} trades, {b['wins']:.0%} wins "
           f"(control {control}: {ctrl['avg']:+.2%} over {ctrl['n']})\n"
           f"**Replaced:** {worst.key} {worst.name}: {w['avg']:+.2%} avg over {w['n']} trades\n"
           f"**{worst.key} now trades:** {new.name} - the winner's rules with one change: {tweak_name}\n"
           f"**Rules:** {new.describe()}\n"
           f"{worst.key}'s ranking restarts today; open trades in {worst.accounts[0]}-{worst.accounts[-1]} "
           f"now follow the new exits.")
    journal.post(msg)
    return msg
