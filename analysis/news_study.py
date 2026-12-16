"""
News replay study (runs in GitHub Actions, read-only, places no orders).

Replays the last DAYS of Alpaca news headlines through the same keyword reader the news
accounts use (trading/news.py), then looks at what each stock actually did after the story:
the price when our bot would have bought (1 minute later), and how a set of stop/target exits
would have worked out over the next 3 trading days. Every story becomes one "event", so the
result is thousands of would-have-been trades instead of the handful the live accounts made.

It answers:
  * which kinds of news are followed by gains (analyst upgrade vs. price-target raise vs.
    coverage start, buyback, approval, deal, earnings, ...)
  * whether chasing hurts: how far the stock had already moved before we could buy
  * whether waiting a few minutes helps, and which time of day works
  * whether the headline really names the company (the feed sometimes tags a US ticker on a
    foreign company with a similar name: "Polenergia" -> PEP)
  * which stop/target exit fits news trades
Every finding is checked on the older 70% and the newer 30% of events separately.

    python analysis/news_study.py OUT_DIR [DAYS]
"""
import os
import re
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "trading"))
import news  # noqa: E402

from alpaca.data.historical import StockHistoricalDataClient  # noqa: E402
from alpaca.data.historical.news import NewsClient  # noqa: E402
from alpaca.data.requests import NewsRequest, StockBarsRequest  # noqa: E402
from alpaca.data.timeframe import TimeFrame  # noqa: E402
from alpaca.trading.client import TradingClient  # noqa: E402

ET = "America/New_York"
KEY, SECRET = os.environ["ALPACA_API_KEY"], os.environ["ALPACA_SECRET_KEY"]
SLIP = 0.0005          # 0.05% each way for the spread on market orders
EXITS = [(0.015, 0.03), (0.02, 0.03), (0.02, 0.04), (0.03, 0.06), (0.04, 0.06), (0.04, 0.10), (0.05, 0.05), (0.05, 0.10), (0.03, 0.03)]
HOLD_DAYS = 3


def call(fn, *a, **k):
    for i in range(6):
        try:
            return fn(*a, **k)
        except Exception as e:  # rate limit / network: back off
            if i == 5:
                raise
            print(f"  retry after {e!s:.80}")
            time.sleep(3 * (i + 1))


# ----------------------------------------------------------------------------- headline helpers
SUBKINDS = [
    ("upgrade", r"\b(?:upgrades?|upgraded)\b"),
    ("coverage start", r"\b(?:initiates?|starts?|resumes?|assumes?) (?:coverage|at|on)\b"),
    ("top pick", r"top pick"),
    ("price target raise", r"(?:raises?|boosts?|lifts?|increases?) (?:\w+ )?price target"),
    ("earnings beat", r"\bbeats?\b|tops? (?:estimates|expectations)|above (?:estimates|expectations)|better[- ]than[- ]expected"),
    ("guidance raise", r"(?:raises?|boosts?|lifts?|hikes?) (?:\w+ )?(?:guidance|outlook|forecast)"),
    ("FDA / regulator", r"\bfda\b|\bema\b|approv|clearance|designation"),
    ("trial results", r"phase \d|topline|primary endpoint|trial"),
    ("buyout / merger", r"acquired|buyout|takeover|merger|go(?:es|ing)? private|offer|bid"),
    ("contract / order", r"contract|order"),
    ("partnership", r"partner"),
    ("buyback / dividend", r"buyback|repurchase|dividend"),
    ("price jump headline", r"trading higher|jumps?|soars?|surges?|spikes?|rall|rockets?|shares? (?:rise|climb|gain)|high"),
]
_SUB = [(n, re.compile(p, re.I)) for n, p in SUBKINDS]
_NAME_JUNK = re.compile(r"\b(?:the|inc|corp|corporation|co|company|ltd|limited|plc|holdings?|group|class [a-z]|"
                        r"common stock|ordinary shares|ads|adr|american depositary shares?|n\.?v|s\.?a|ag|se|lp|"
                        r"trust|international|technologies|incorporated)\b\.?", re.I)


def subkind(headline: str) -> str:
    for n, p in _SUB:
        if p.search(headline):
            return n
    return "other"


def names_company(headline: str, sym: str, asset_name: str) -> bool:
    """True when the headline names the tagged company (or its ticker)."""
    if re.search(rf"\b{re.escape(sym)}\b", headline):
        return True
    words = [w for w in re.split(r"[^A-Za-z0-9&']+", _NAME_JUNK.sub(" ", asset_name or "")) if len(w) >= 3]
    return bool(words) and words[0].lower() in headline.lower()


# ----------------------------------------------------------------------------- data
def fetch_news(days: int) -> list:
    client = NewsClient(KEY, SECRET, raw_data=True)
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    out, token, pages = [], None, 0
    while True:
        req = dict(start=start, end=end, sort="desc", limit=50, include_content=False)
        if token:
            req["page_token"] = token
        raw = call(client.get_news, NewsRequest(**req))
        items = raw.get("news", []) if isinstance(raw, dict) else raw
        token = raw.get("next_page_token") if isinstance(raw, dict) else None
        pages += 1
        for it in items or []:
            h, s = it.get("headline") or "", it.get("summary") or ""
            out.append(news.Article(str(it.get("id")), h, s, list(it.get("symbols") or []),
                                    news._when(it.get("created_at")), it.get("source") or "", news.classify(h, s)))
        if pages % 100 == 0:
            print(f"  news pages {pages}, {len(out)} stories, back to {out[-1].created:%Y-%m-%d}")
        if not token:
            break
    print(f"news: {len(out)} stories in {pages} pages")
    return out


def bars(client, syms, tf, start, end) -> dict:
    out = {}
    syms = sorted(syms)
    for i in range(0, len(syms), 100):
        raw = call(client.get_stock_bars, StockBarsRequest(symbol_or_symbols=syms[i:i + 100], timeframe=tf,
                                                            start=start, end=end, feed="iex"))
        for s, bl in (raw or {}).items():
            if bl:
                df = pd.DataFrame(bl)
                df["t"] = pd.to_datetime(df["t"], utc=True)
                out[s] = df.set_index("t").sort_index()
    return out


# ----------------------------------------------------------------------------- simulation
def simulate(entry: float, lows: np.ndarray, highs: np.ndarray, last: float, stop: float, target: float) -> float:
    """% result: bars in time order (minutes today, then daily bars); stop first if both are
    touched in the same bar, else sell at the last close."""
    lo, hi = entry * (1 - stop), entry * (1 + target)
    s = np.flatnonzero(lows <= lo)
    t = np.flatnonzero(highs >= hi)
    s0 = s[0] if len(s) else 10**9
    t0 = t[0] if len(t) else 10**9
    if s0 == t0 == 10**9:
        return last / entry - 1
    return -stop if s0 <= t0 else target


def main():
    out_dir = sys.argv[1]
    days_back = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    os.makedirs(out_dir, exist_ok=True)

    arts = fetch_news(days_back)
    assets = {a["symbol"]: a for a in TradingClient(KEY, SECRET, paper=True, raw_data=True).get_all_assets()}

    ev = []
    for a in arts:
        if not (a.read.kinds or a.read.bad) or not news.about_one_stock(a):
            continue
        t = pd.Timestamp(a.created).tz_convert(ET)
        mins = t.hour * 60 + t.minute
        if t.weekday() >= 5 or not (9 * 60 + 31 <= mins <= 15 * 60 + 30):
            continue   # the bot only buys during market hours
        for sym in a.symbols:
            asset = assets.get(sym)
            if not asset or not asset.get("tradable") or asset.get("exchange") in ("OTC", "CRYPTO"):
                continue
            ev.append(dict(id=a.id, sym=sym, t=a.created, mins=mins, headline=a.headline, source=a.source,
                           kinds=",".join(sorted(a.read.kinds)) or "-", bad=len(a.read.bad), score=a.read.score,
                           good=a.read.good, sub=subkind(a.headline),
                           named=names_company(a.headline, sym, asset.get("name", ""))))
    ev = pd.DataFrame(ev)
    print(f"events: {len(ev)} (market-hours, one-stock, classified)")
    if ev.empty:
        return

    sd = StockHistoricalDataClient(KEY, SECRET, raw_data=True)
    t0, t1 = ev.t.min() - timedelta(days=5), datetime.now(timezone.utc) - timedelta(minutes=20)
    daily = bars(sd, set(ev.sym), TimeFrame.Day, t0, t1)
    print(f"daily bars for {len(daily)} symbols")

    rows = []
    ev["date"] = ev.t.dt.tz_convert(ET).dt.date
    for d, grp in ev.groupby("date"):
        day_start = pd.Timestamp(d).tz_localize(ET).tz_convert("UTC") + timedelta(hours=9, minutes=30)
        minute = bars(sd, set(grp.sym), TimeFrame.Minute, day_start, min(day_start + timedelta(hours=6, minutes=30), t1))
        for _, e in grp.iterrows():
            m, dly = minute.get(e.sym), daily.get(e.sym)
            if m is None or dly is None or len(m) < 30:
                continue
            dd = dly.index.tz_convert(ET).date
            prev = dly[dd < d]
            nxt = dly[dd > d].iloc[:HOLD_DAYS - 1]   # day of the news + 2 more = 3 trading days
            if prev.empty:
                continue
            pub = pd.Timestamp(e.t)
            before = m[m.index <= pub]
            p_pub = before["c"].iloc[-1] if len(before) else None
            pre15 = m[m.index <= pub - timedelta(minutes=15)]
            r = dict(e)
            r.update(prev_close=prev["c"].iloc[-1], p_pub=p_pub,
                     pre15=(p_pub / pre15["c"].iloc[-1] - 1) if p_pub and len(pre15) else np.nan)
            for delay in (1, 5, 15, 30):
                after = m[m.index >= pub + timedelta(minutes=delay)]
                if after.empty:
                    continue
                entry = after["o"].iloc[0] * (1 + SLIP)
                rest = after.iloc[1:]
                r[f"today_at_{delay}"] = entry / r["prev_close"] - 1
                r[f"r30_{delay}"] = (rest["c"].iloc[min(29, len(rest) - 1)] / entry - 1) if len(rest) else np.nan
                r[f"close_{delay}"] = m["c"].iloc[-1] / entry - 1
                r[f"d3_{delay}"] = (nxt["c"].iloc[-1] if len(nxt) else m["c"].iloc[-1]) * (1 - SLIP) / entry - 1
                lows = np.concatenate([rest["l"].to_numpy(), nxt["l"].to_numpy()])
                highs = np.concatenate([rest["h"].to_numpy(), nxt["h"].to_numpy()])
                last = nxt["c"].iloc[-1] if len(nxt) else m["c"].iloc[-1]
                for st, tg in EXITS:
                    r[f"x{st:g}/{tg:g}_{delay}"] = simulate(entry, lows, highs, last, st, tg) - SLIP
            if "today_at_1" in r:
                r["run_up"] = r["today_at_1"] - (p_pub / r["prev_close"] - 1 if p_pub else np.nan)
                rows.append(r)
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(out_dir, "news_events.csv"), index=False)
    print(f"simulated: {len(df)} events")
    report(df, out_dir, days_back)


# ----------------------------------------------------------------------------- report
MAIN = "x0.02/0.04_1"   # the most common live exit, bought 1 minute after the story


def stat(d: pd.DataFrame, col: str = MAIN) -> str:
    v = d[col].dropna()
    if len(v) < 5:
        return f"{len(v)} | - | - |"
    return f"{len(v)} | {(v > 0).mean():.0%} | {v.mean():+.2%} |"


def table(df: pd.DataFrame, by, title: str, col: str = MAIN, min_n: int = 15) -> list:
    cut = df.t.quantile(0.7)
    old, new = df[df.t <= cut], df[df.t > cut]
    lines = [f"### {title}", "", "| Group | Events | Wins | Avg | Older 70%: n / avg | Newer 30%: n / avg |",
             "|---|---|---|---|---|---|"]
    groups = df.groupby(by, observed=True)
    order = groups[col].mean().sort_values(ascending=False).index
    for g in order:
        d = groups.get_group(g)
        if d[col].notna().sum() < min_n:
            continue
        o, n = old[old.index.isin(d.index)][col].dropna(), new[new.index.isin(d.index)][col].dropna()
        lines.append(f"| {g} | {stat(d, col)} {len(o)} / {o.mean():+.2%} | {len(n)} / {n.mean():+.2%} |")
    return lines + [""]


def report(df: pd.DataFrame, out_dir: str, days_back: int):
    good = df[df.good]
    L = [f"# News replay study", "",
         f"{len(df)} stories ({len(good)} read as good news) from the last {days_back} days, replayed with the live "
         f"news reader. Unless a table says otherwise: bought 1 minute after the story at the next minute's open "
         f"(+0.05% spread), stop -2% / target +4%, sold at the close of the 3rd trading day. 'Avg' is the average "
         f"result per trade. A row counts as real when the older and newer halves agree.", ""]
    L += table(good, "sub", "Good news by type of headline")
    L += table(good, "named", "Does the headline name the tagged company?")
    L += table(good, "source", "Good news by source", min_n=30)
    good = good.copy()
    good["today"] = pd.cut(good.today_at_1, [-1, -0.03, -0.01, 0, 0.01, 0.02, 0.04, 0.08, 5],
                           labels=["< -3%", "-3 to -1%", "-1 to 0%", "0 to +1%", "+1 to +2%", "+2 to +4%", "+4 to +8%", "> +8%"])
    L += table(good, "today", "Chasing: how far the stock was already up today when we bought")
    good["runup"] = pd.cut(good.run_up, [-1, -0.005, 0.005, 0.01, 0.02, 5],
                           labels=["fell after story", "flat (+/-0.5%)", "+0.5 to 1%", "+1 to 2%", "> +2% after story"])
    L += table(good, "runup", "Move between the story and our buy (1 minute later)")
    good["hour"] = pd.cut(good.mins, [0, 600, 660, 780, 900, 2000],
                          labels=["9:31-10:00", "10:00-11:00", "11:00-1:00", "1:00-3:00", "3:00-3:30"])
    L += table(good, "hour", "Time of day (ET)")
    L += table(good, "score", "Reader score")

    # delay and exits on all good news
    L += ["### Waiting before buying (all good news)", "", "| Bought after | Events | Wins | Avg |", "|---|---|---|---|"]
    for dl in (1, 5, 15, 30):
        L.append(f"| {dl} min | {stat(good, f'x0.02/0.04_{dl}')}")
    L += ["", "### Exits (all good news, bought after 1 minute)", "", "| Exit | Events | Wins | Avg |", "|---|---|---|---|"]
    for st, tg in EXITS:
        L.append(f"| stop -{st:.1%} / target +{tg:.0%} | {stat(good, f'x{st:g}/{tg:g}_1')}")
    for c, n in [("r30_1", "sell after 30 minutes"), ("close_1", "sell at today's close"), ("d3_1", "hold 3 days, no stop")]:
        L.append(f"| {n} | {stat(good, c)}")
    L.append("")

    bad = df[(df.score < 0) & (df.today_at_1 <= -0.05)]
    L += ["### Bad news after a 5%+ drop (the 'bounce' group)", "", "| Exit | Events | Wins | Avg |", "|---|---|---|---|"]
    for st, tg in [(0.04, 0.06), (0.03, 0.06), (0.05, 0.10)]:
        L.append(f"| stop -{st:.0%} / target +{tg:.0%} | {stat(bad, f'x{st:g}/{tg:g}_1')}")
    L.append("")

    # best simple filters found, then checked on the newer 30%
    L += ["### Combined filters (good news, named company)", "", "| Filter | Events | Wins | Avg |", "|---|---|---|---|"]
    g2 = good[good.named]
    for name, d in [
        ("all named", g2),
        ("named, up at most +2% today", g2[g2.today_at_1 <= 0.02]),
        ("named, up at most +2% today, run-up under 1%", g2[(g2.today_at_1 <= 0.02) & (g2.run_up < 0.01)]),
        ("named, down today", g2[g2.today_at_1 < 0]),
        ("named upgrades only", g2[g2["sub"] == "upgrade"]),
        ("named upgrades, up at most +2%", g2[(g2["sub"] == "upgrade") & (g2.today_at_1 <= 0.02)]),
    ]:
        L.append(f"| {name} | {stat(d)}")
    L.append("")
    L += ["### Examples: headlines whose tag doesn't match the company", ""]
    for _, r in df[~df.named].drop_duplicates("headline").head(15).iterrows():
        L.append(f"- {r.sym}: {r.headline[:120]}")
    with open(os.path.join(out_dir, "NEWS.md"), "w") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
