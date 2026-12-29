"""
Coin slide filter study (runs in GitHub Actions, read-only, places no orders).

Question: would a filter on our own coins have cut losses like Dec 25-29 without blocking the
good days? The Bitcoin filter only looks at BTC; on Christmas night and Dec 27 the smaller coins
slid while BTC barely moved, and trades already open stopped out together.

Uses the bot's REAL trades (crypto/trades.csv on the trading-data branch, opened since Dec 6)
and 5-minute prices from Alpaca. For each candidate rule it replays history and reports:

  A "block buys"        trades opened while the filter was on are skipped (their real
                        result is removed)
  B "block + sell"      as A, and trades already open when the filter turns on are sold at
                        that moment's price instead of their real exit

The filter: the average move of AVAX, DOT and LTC over the last W hours is below T; once on,
it stays on for at least P hours. Results are split into Dec 6-24 (mostly good days) and
Dec 25-29 (the slide), so a rule that only helps by sitting out the good days shows up.
Simplification: a skipped buy is not replaced by a later one (the real bot would buy again).

    python analysis/coin_slide_study.py TRADES_CSV OUT_DIR
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from alpaca.data.historical import CryptoHistoricalDataClient
from alpaca.data.requests import CryptoBarsRequest
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

ET = ZoneInfo("America/New_York")
BASKET = ["AVAX/USD", "DOT/USD", "LTC/USD"]
ALL = BASKET + ["XRP/USD", "BTC/USD"]
FEE = 0.0025            # per side, as in the bot's books
START = "2026-12-06"
SPLIT = "2026-12-25"
WINDOWS = [2, 4, 6, 12]
FLOORS = [-0.01, -0.015, -0.02, -0.03]
PAUSES = [0, 3, 6]


def bars(start: datetime, end: datetime) -> pd.DataFrame:
    client = CryptoHistoricalDataClient(os.environ["ALPACA_API_KEY"], os.environ["ALPACA_SECRET_KEY"], raw_data=True)
    raw = client.get_crypto_bars(CryptoBarsRequest(symbol_or_symbols=ALL, timeframe=TimeFrame(5, TimeFrameUnit.Minute),
                                                   start=start, end=end)) or {}
    cols = {}
    for sym, bs in raw.items():
        s = pd.Series({pd.Timestamp(b["t"]): b["c"] for b in bs}).sort_index()
        cols[sym] = s
    df = pd.DataFrame(cols).sort_index()
    idx = pd.date_range(df.index[0].floor("5min"), df.index[-1].ceil("5min"), freq="5min", tz="UTC")
    return df.reindex(df.index.union(idx)).ffill().reindex(idx)


def load_trades(path: str) -> pd.DataFrame:
    t = pd.read_csv(path)
    for c in ("Bought", "Sold"):
        t[c] = pd.to_datetime(t[c], format="mixed").dt.tz_localize(ET).dt.tz_convert("UTC")
    t = t[t.Bought >= pd.Timestamp(START, tz=ET)].copy()
    return t[t.Coin.isin(BASKET + ["XRP/USD"])]


def filter_on(px: pd.DataFrame, window_h: int, floor: float, pause_h: int) -> pd.Series:
    n = window_h * 12
    move = (px[BASKET] / px[BASKET].shift(n) - 1).mean(axis=1)
    trig = move < floor
    if pause_h:
        # on for at least pause_h after the last bar that tripped it
        hrs = pd.Series((px.index - px.index[0]).total_seconds() / 3600, index=px.index)
        last = hrs.where(trig).ffill()
        since = hrs - last
        return trig | (since < pause_h)
    return trig


def replay(t: pd.DataFrame, px: pd.DataFrame, on: pd.Series) -> dict:
    at = lambda ts: on.asof(ts) if ts >= on.index[0] else False   # noqa: E731
    blocked = t.Bought.map(at).astype(bool)
    base = t["Gain/Loss $"]
    a = base.where(~blocked, 0.0)
    b = a.copy()
    starts = on & ~on.shift(1, fill_value=False)
    trig_times = on.index[starts.values]
    for i, r in t[~blocked].iterrows():
        k = trig_times[(trig_times > r.Bought) & (trig_times < r.Sold)]
        if len(k):
            tt = k[0]
            p0, p1 = px[r.Coin].asof(r.Bought), px[r.Coin].asof(tt)
            if p0 and p1 and not np.isnan(p0) and not np.isnan(p1):
                b[i] = r["$ in"] * (1 - FEE) * (p1 / p0) * (1 - FEE) - r["$ in"]
    hours_on = on.mean()
    return {"blocked": int(blocked.sum()), "A": a, "B": b, "hours_on": hours_on}


def main():
    trades_csv, out_dir = sys.argv[1], sys.argv[2]
    t = load_trades(trades_csv)
    px = bars(t.Bought.min() - timedelta(hours=14), datetime.now(timezone.utc))
    early = t.Bought < pd.Timestamp(SPLIT, tz=ET)
    real_e, real_l = t.loc[early, "Gain/Loss $"].sum(), t.loc[~early, "Gain/Loss $"].sum()
    rows = []
    for w in WINDOWS:
        for fl in FLOORS:
            for p in PAUSES:
                r = replay(t, px, filter_on(px, w, fl, p))
                for kind in ("A", "B"):
                    s = r[kind]
                    rows.append({"rule": f"{w}h < {fl:.1%}, pause {p}h", "kind": kind,
                                 "time on": f"{r['hours_on']:.0%}", "buys blocked": r["blocked"],
                                 "Dec 6-24 change $": round(s[early].sum() - real_e, 2),
                                 "Dec 25-29 change $": round(s[~early].sum() - real_l, 2),
                                 "total change $": round(s.sum() - real_e - real_l, 2)})
    df = pd.DataFrame(rows)
    df["both periods ok"] = (df["Dec 6-24 change $"] > -10) & (df["Dec 25-29 change $"] > 0)
    best = df.sort_values("total change $", ascending=False)
    os.makedirs(out_dir, exist_ok=True)
    lines = ["# Coin slide filter study", "",
             f"Real trades opened {START} to now: {len(t)}, profit ${real_e + real_l:,.2f} "
             f"(Dec 6-24 ${real_e:,.2f}, Dec 25-29 ${real_l:,.2f}).", "",
             "A = block new buys; B = also sell open trades when the filter turns on. "
             "Changes are versus what really happened (positive = better).", "",
             "## Top 15 by total change", "", best.head(15).to_markdown(index=False), "",
             "## Rules that helped in the slide and cost under $10 in Dec 6-24", "",
             best[best["both periods ok"]].head(15).to_markdown(index=False), ""]
    md = "\n".join(lines)
    open(os.path.join(out_dir, "COIN_SLIDE.md"), "w").write(md)
    df.to_csv(os.path.join(out_dir, "coin_slide.csv"), index=False)
    print(md)
    for _, r in df.iterrows():
        print("ROW," + ",".join(str(v) for v in r.values))


if __name__ == "__main__":
    main()
