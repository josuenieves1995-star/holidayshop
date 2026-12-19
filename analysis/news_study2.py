"""
Stock news replay study, part 2 (runs in GitHub Actions, read-only, places no orders).

Part 1 (news_study.py) only replayed stories published while the market was open. Most big
company news - earnings, FDA decisions, deals, upgrades - comes out before the open or after the
close, so this study adds those "overnight" stories: the bot would buy on the next morning, at
9:31, 9:45, 10:00 or 10:30. It also tests the "bounce after a crash" idea in more variants, and
holds for up to 5 trading days, over a longer stretch of news (default 120 days).

Ideas tested (every one checked on the older 70% and newer 30% of stories separately):
  * earnings drift   - stocks that gap up on an earnings beat / raised guidance keep rising
  * gap-down bounce  - stocks that gap down 5%+ on bad news recover part of it
  * intraday bounce  - stocks down 5%+ during the day on bad news recover (part 1's winner)
  * upgrades at open - analyst upgrades published before the open
  * plain gaps       - any big gap up / down, whatever the news

    python analysis/news_study2.py OUT_DIR [DAYS]
"""
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import news_study as P1  # noqa: E402  (news reader, fetchers, helpers)
from news_study import news, ET, SLIP, KEY, SECRET, bars, subkind, names_company, simulate  # noqa: E402

from alpaca.data.historical import StockHistoricalDataClient  # noqa: E402
from alpaca.data.timeframe import TimeFrame  # noqa: E402
from alpaca.trading.client import TradingClient  # noqa: E402

EXITS = [(0.02, 0.04), (0.03, 0.06), (0.04, 0.06), (0.05, 0.10), (0.08, 0.15), (0.08, 1.0)]   # (0.08, 1.0) = wide stop, no target
HOLDS = [1, 3, 5]
DELAYS_OPEN = {"9:31": 1, "9:45": 15, "10:00": 30, "10:30": 60}


def session_of(t: pd.Timestamp) -> str | None:
    mins = t.hour * 60 + t.minute
    if t.weekday() < 5 and 9 * 60 + 31 <= mins <= 15 * 60 + 30:
        return "market"
    if t.weekday() < 5 and 9 * 60 + 30 <= mins < 9 * 60 + 31 or 15 * 60 + 30 < mins < 16 * 60:
        return None          # the last half hour / first minute: skip
    return "overnight"


def outcomes(entry: float, rest: pd.DataFrame, nxt: pd.DataFrame, today_close: float) -> dict:
    """Results of each exit (stop/target) for each holding period, plus plain holds."""
    r = {}
    for hold in HOLDS:
        days = nxt.iloc[:hold - 1]
        lows = np.concatenate([rest["l"].to_numpy(), days["l"].to_numpy()])
        highs = np.concatenate([rest["h"].to_numpy(), days["h"].to_numpy()])
        last = days["c"].iloc[-1] if len(days) else today_close
        r[f"hold{hold}"] = last * (1 - SLIP) / entry - 1
        for st, tg in EXITS:
            r[f"x{st:g}/{tg:g}_d{hold}"] = simulate(entry, lows, highs, last, st, tg) - SLIP
    return r


def main():
    out_dir = sys.argv[1]
    days_back = int(sys.argv[2]) if len(sys.argv) > 2 else 120
    os.makedirs(out_dir, exist_ok=True)
    arts = P1.fetch_news(days_back)
    assets = {a["symbol"]: a for a in TradingClient(KEY, SECRET, paper=True, raw_data=True).get_all_assets()}

    ev = []
    for a in arts:
        if not (a.read.kinds or a.read.bad) or not news.about_one_stock(a):
            continue
        t = pd.Timestamp(a.created).tz_convert(ET)
        sess = session_of(t)
        if sess is None:
            continue
        for sym in a.symbols:
            asset = assets.get(sym)
            if not asset or not asset.get("tradable") or asset.get("exchange") in ("OTC", "CRYPTO"):
                continue
            if not names_company(a.headline, sym, asset.get("name", "")):
                continue      # the live bot now skips wrongly tagged stories too
            ev.append(dict(id=a.id, sym=sym, t=a.created, session=sess, headline=a.headline,
                           kinds=",".join(sorted(a.read.kinds)) or "-", score=a.read.score, good=a.read.good,
                           bad=a.read.score < 0, sub=subkind(a.headline)))
    ev = pd.DataFrame(ev)
    print(f"events: {len(ev)} ({(ev.session == 'overnight').sum()} overnight)")

    sd = StockHistoricalDataClient(KEY, SECRET, raw_data=True)
    t1 = datetime.now(timezone.utc) - timedelta(minutes=20)
    daily = bars(sd, set(ev.sym), TimeFrame.Day, ev.t.min() - timedelta(days=7), t1)
    print(f"daily bars for {len(daily)} symbols")

    # The trading day each story is traded on: the same day (market hours) or the next session.
    def trade_day(e):
        dly = daily.get(e.sym)
        if dly is None:
            return None
        dates = sorted(set(dly.index.tz_convert(ET).date))
        local = pd.Timestamp(e.t).tz_convert(ET)
        if e.session == "market":
            return local.date() if local.date() in dates else None
        after = [d for d in dates if d > local.date() or (d == local.date() and local.hour * 60 + local.minute < 9 * 60 + 30)]
        return after[0] if after else None
    ev["day"] = ev.apply(trade_day, axis=1)
    ev = ev.dropna(subset=["day"])
    # one row per stock per trading day and session (several stories about one event = one trade)
    ev = ev.sort_values("t").drop_duplicates(["sym", "day", "session"], keep="first")
    print(f"distinct stock-days: {len(ev)}")

    rows = []
    for d, grp in ev.groupby("day"):
        start = pd.Timestamp(d).tz_localize(ET).tz_convert("UTC") + timedelta(hours=9, minutes=30)
        minute = bars(sd, set(grp.sym), TimeFrame.Minute, start, min(start + timedelta(hours=6, minutes=30), t1))
        for _, e in grp.iterrows():
            m, dly = minute.get(e.sym), daily.get(e.sym)
            if m is None or dly is None or len(m) < 60:
                continue
            dd = dly.index.tz_convert(ET).date
            prev, nxt = dly[dd < d], dly[dd > d].iloc[:max(HOLDS) - 1]
            if prev.empty:
                continue
            pc = prev["c"].iloc[-1]
            base = dict(e)
            base.update(prev_close=pc, price=m["o"].iloc[0], gap=m["o"].iloc[0] / pc - 1)
            if e.session == "overnight":
                entries = {k: start + timedelta(minutes=v) for k, v in DELAYS_OPEN.items()}
            else:
                entries = {"1 min after": pd.Timestamp(e.t) + timedelta(minutes=1)}
            for label, when in entries.items():
                after = m[m.index >= when]
                if len(after) < 2:
                    continue
                entry = after["o"].iloc[0] * (1 + SLIP)
                r = dict(base, entry_at=label, move=entry / pc - 1)
                r.update(outcomes(entry, after.iloc[1:], nxt, m["c"].iloc[-1]))
                rows.append(r)
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(out_dir, "news_events2.csv"), index=False)
    print(f"simulated rows: {len(df)}")
    report(df, out_dir, days_back)


# ----------------------------------------------------------------------------- report
def s(d: pd.DataFrame, col: str, cut) -> str:
    v = d[col].dropna()
    if len(v) < 8:
        return ""
    o, n = d[d.t <= cut][col].dropna(), d[d.t > cut][col].dropna()
    return (f"{len(v)} | {(v > 0).mean():.0%} | **{v.mean():+.2%}** | {o.mean():+.2%} ({len(o)}) | "
            f"{n.mean():+.2%} ({len(n)}) |")


HEAD = ["| Idea · variant | Trades | Wins | Avg | Older 70% | Newer 30% |", "|---|---|---|---|---|---|"]


def best_exits(name: str, d: pd.DataFrame, cut, top: int = 4) -> list:
    """The best exit/hold columns for one idea, plus the most common live exit for comparison."""
    cols = [c for c in d.columns if c.startswith("x") or c.startswith("hold")]
    means = {c: d[c].mean() for c in cols if d[c].notna().sum() >= 8}
    order = sorted(means, key=means.get, reverse=True)[:top]
    if "x0.02/0.04_d3" not in order and "x0.02/0.04_d3" in means:
        order.append("x0.02/0.04_d3")
    out = []
    for c in order:
        lab = c.replace("x0.08/1_d", "stop -8%, no target, hold ").replace("_d", ", hold ")
        lab = lab.replace("hold1", "sell at close").replace("hold3", "hold 3 days").replace("hold5", "hold 5 days")
        if c.startswith("x"):
            st, tg = c[1:].split("_")[0].split("/")
            if tg != "1":
                lab = f"stop -{float(st):.0%} / target +{float(tg):.0%}, hold {c.split('_d')[1]} d"
        line = s(d, c, cut)
        if line:
            out.append(f"| {name} · {lab} | {line}")
    return out


def report(df: pd.DataFrame, out_dir: str, days_back: int):
    cut = df.t.quantile(0.7)
    on, mk = df[df.session == "overnight"], df[df.session == "market"]
    on10 = on[on.entry_at == "10:00"]
    L = ["# Stock news replay study, part 2", "",
         f"{df.drop_duplicates(['sym', 'day', 'session']).shape[0]} stock-days with news over the last {days_back} days "
         f"({on.drop_duplicates(['sym', 'day']).shape[0]} with overnight news, {len(mk)} during market hours). "
         "Wrongly tagged stories are excluded. Prices include a 0.05% spread each way. 'Avg' is the average result "
         "per trade; an idea counts as real when the older and newer columns are both positive.", ""]

    ideas = {
        "Earnings beat, gap up 2-15%": on10[on10["sub"].isin(["earnings beat", "guidance raise"]) & on10.good & on10.gap.between(0.02, 0.15)],
        "Earnings beat, gap up 5-15%": on10[on10["sub"].isin(["earnings beat", "guidance raise"]) & on10.good & on10.gap.between(0.05, 0.15)],
        "Good news overnight, gap up 3-15%": on10[on10.good & on10.gap.between(0.03, 0.15)],
        "Upgrade overnight, any gap under +5%": on10[(on10["sub"] == "upgrade") & on10.good & (on10.gap < 0.05)],
        "Good news overnight, gap under +1%": on10[on10.good & (on10.gap < 0.01)],
        "Bad news overnight, gap down 5%+": on10[on10.bad & (on10.gap <= -0.05)],
        "Bad news overnight, gap down 10%+": on10[on10.bad & (on10.gap <= -0.10)],
        "Any news overnight, gap down 5%+": on10[on10.gap <= -0.05],
        "Any news overnight, gap up 8%+": on10[on10.gap >= 0.08],
        "Bad news in market hours, down 5%+": mk[mk.bad & (mk.move <= -0.05)],
        "Bad news in market hours, down 8%+": mk[mk.bad & (mk.move <= -0.08)],
        "Any news in market hours, down 5%+": mk[mk.move <= -0.05],
        "Good news in market hours (part 1 rule)": mk[mk.good],
    }
    L += ["## Each idea with its best exits", "", "Bought at 10:00 for overnight news, 1 minute after the story "
          "for market-hours news.", ""] + HEAD
    for name, d in ideas.items():
        L += best_exits(name, d, cut)
    L.append("")

    L += ["## Best time to buy after overnight news (stop -5% / target +10%, hold 3 days)", ""] + HEAD
    for name, cond in [("Bad news, gap down 5%+", lambda x: x.bad & (x.gap <= -0.05)),
                       ("Earnings beat, gap up 2-15%", lambda x: x["sub"].isin(["earnings beat", "guidance raise"]) & x.good & x.gap.between(0.02, 0.15)),
                       ("Good news, gap up 3-15%", lambda x: x.good & x.gap.between(0.03, 0.15))]:
        for when in DELAYS_OPEN:
            d = on[(on.entry_at == when)]
            d = d[cond(d)]
            line = s(d, "x0.05/0.1_d3", cut)
            if line:
                L.append(f"| {name} · bought {when} | {line}")
    L.append("")

    L += ["## Price filter (bounce ideas, stop -5% / target +10%, hold 3 days)", ""] + HEAD
    for name, d in [("Overnight bad news, gap down 5%+", ideas["Bad news overnight, gap down 5%+"]),
                    ("Market-hours bad news, down 5%+", ideas["Bad news in market hours, down 5%+"])]:
        for lo, hi, lab in [(0, 5, "under $5"), (5, 20, "$5-20"), (20, 1e9, "over $20")]:
            line = s(d[d.price.between(lo, hi)], "x0.05/0.1_d3", cut)
            if line:
                L.append(f"| {name} · {lab} | {line}")
    L.append("")

    L += ["## Overnight news by type (bought 10:00, stop -5% / target +10%, hold 3 days)", ""] + HEAD
    for (sub, mood), d in on10.assign(mood=np.where(on10.good, "good", np.where(on10.bad, "bad", "mixed"))).groupby(["sub", "mood"]):
        line = s(d, "x0.05/0.1_d3", cut)
        if line:
            L.append(f"| {sub} · {mood} | {line}")
    L.append("")

    L += ["## How often each idea happens", ""]
    nd = max(df.day.nunique(), 1)
    for name, d in ideas.items():
        L.append(f"- {name}: {len(d) / nd:.1f} a trading day")
    with open(os.path.join(out_dir, "NEWS2.md"), "w") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
