"""
Crypto news replay study (runs in GitHub Actions, read-only, places no orders).

Replays the last DAYS of Alpaca news and measures what our coins (AVAX, DOT, LTC, XRP) did
after each kind of story, compared with the coins' normal drift over the same period. Stories
are sorted into categories, several per story:

  coin        about one of our coins (feed tag or name in the headline)
  bitcoin     about Bitcoin              ether      about Ether
  crypto co.  about a crypto-linked stock: Coinbase, MicroStrategy, Robinhood, miners,
              Bitcoin/Ether ETFs (IBIT, FBTC, GBTC, ETHA ...), Circle, Galaxy
  etf flows   ETF inflows / outflows     macro      Fed, rates, inflation, jobs, tariffs, yields
  regulation  SEC, Congress, stablecoin rules, ETF decisions
  hack        hacks, exploits, outages   big tech   Nvidia/Apple/Microsoft/... (risk mood)

and read as good / bad / neutral with the stock reader plus crypto words. For each category and
mood it reports the average move of the four coins 30 min, 2 h, 6 h and 24 h later, minus the
normal move over any 30 min / 2 h / ... in the period ("excess"), plus a simulated trade
(bought 1 min after the story, +1.5% target / -2.5% stop, sold after 24 h, 0.4% round-trip fee).
Every finding is checked on the older 70% and newer 30% of stories.

    python analysis/crypto_news_study.py OUT_DIR [DAYS]
"""
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "trading"))
import news  # noqa: E402

from alpaca.data.historical import CryptoHistoricalDataClient  # noqa: E402
from alpaca.data.historical.news import NewsClient  # noqa: E402
from alpaca.data.requests import CryptoBarsRequest, NewsRequest  # noqa: E402
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit  # noqa: E402

KEY, SECRET = os.environ["ALPACA_API_KEY"], os.environ["ALPACA_SECRET_KEY"]
COINS = ["AVAX/USD", "DOT/USD", "LTC/USD", "XRP/USD"]
HORIZONS = {"30m": 6, "2h": 24, "6h": 72, "24h": 288}     # in 5-minute bars
FEE = 0.004
TARGET, STOP = 0.015, 0.025

COIN_NAMES = {
    "AVAX": re.compile(r"\bavalanche\b|\bAVAX\b", re.I),
    "DOT": re.compile(r"\b(?i:polkadot)\b|\bDOT\b"),
    "LTC": re.compile(r"\blitecoin\b|\bLTC\b", re.I),
    "XRP": re.compile(r"\bXRP\b|\bripple\b", re.I),
}
CRYPTO_STOCKS = {"COIN", "MSTR", "HOOD", "MARA", "RIOT", "CLSK", "HUT", "CIFR", "BITF", "WULF", "CORZ", "IREN",
                 "IBIT", "FBTC", "GBTC", "ARKB", "BITB", "BITO", "ETHA", "ETHE", "FETH", "CRCL", "GLXY", "BLSH",
                 "BMNR", "SBET", "XYZ", "SQ", "PYPL"}
BIG_TECH = {"NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "GOOG", "META", "TSLA", "AVGO"}
CATS = {
    "bitcoin": re.compile(r"\bbitcoin\b|\bBTC\b", re.I),
    "ether": re.compile(r"\bether(?:eum)?\b|\bETH\b", re.I),
    "etf flows": re.compile(r"\b(?:inflows?|outflows?)\b", re.I),
    "macro": re.compile(r"\b(?:fed|fomc|powell|federal reserve|rate (?:cut|hike|decision)s?|interest rates?|cpi|"
                        r"inflation|pce|jobs report|payrolls|unemployment|treasury yields?|tariffs?|recession|gdp)\b", re.I),
    "regulation": re.compile(r"\b(?:sec|cftc|congress|senate|stablecoin (?:bill|law|rules?)|regulat\w*|"
                             r"etf (?:approv\w*|decision|filing|application))\b", re.I),
    "hack": re.compile(r"\b(?:hack\w*|exploit\w*|stolen|breach|outage)\b", re.I),
}
_GOOD = re.compile(r"\b(?:ETFs?\b.{0,40}\b(?:approv\w*|launch\w*|inflows?)|partners(?:hip)? with|integrat(?:es|ion)|"
                   r"mainnet|network upgrade|listing|adoption|treasury (?:buy|purchase)|inflows?|rate cuts?|cuts rates|"
                   r"cooler|eases?|(?:surges?|soars?|jumps?|rall(?:y|ies)|climbs?|rebounds?)\b|all-time high|record high)", re.I)
_BAD = re.compile(r"\b(?:hack\w*|exploit\w*|delist\w*|outage|halt\w*|lawsuit|sues|charges?|probe|ban\w*|hotter|"
                  r"rate hikes?|plunges?|tumbles?|crash\w*|slides?|sinks?|falls?|drops?|outflows?|liquidat\w*|sell-?off)\b", re.I)


def call(fn, *a, **k):
    for i in range(6):
        try:
            return fn(*a, **k)
        except Exception as e:
            if i == 5:
                raise
            print(f"  retry after {e!s:.80}")
            time.sleep(3 * (i + 1))


def fetch_news(days: int) -> list[dict]:
    client = NewsClient(KEY, SECRET, raw_data=True)
    end = datetime.now(timezone.utc)
    out = []
    for d in range(days):
        hi, lo = end - timedelta(days=d), end - timedelta(days=d + 1)
        raw = call(client.get_news, NewsRequest(start=lo, end=hi, sort="desc", limit=None, include_content=False))
        out += (raw.get("news", []) if isinstance(raw, dict) else raw) or []
        if d % 10 == 0:
            print(f"  news back to {lo:%Y-%m-%d}: {len(out)} stories")
    return out


def categorize(it: dict) -> tuple[list[str], str]:
    h, s = it.get("headline") or "", it.get("summary") or ""
    tags = {x.replace("/", "").upper() for x in it.get("symbols") or []}
    cats = []
    for base, pat in COIN_NAMES.items():
        if tags & {base, base + "USD"} or pat.search(h):
            cats.append(f"coin:{base}")
    if tags & {"BTC", "BTCUSD"} and "bitcoin" not in cats:
        cats.append("bitcoin")
    if tags & {"ETH", "ETHUSD"}:
        cats.append("ether")
    for c, pat in CATS.items():
        if pat.search(h) and c not in cats:
            cats.append(c)
    if tags & CRYPTO_STOCKS:
        cats.append("crypto co.")
    if tags & BIG_TECH and len(tags) <= 3:
        cats.append("big tech")
    r = news.classify(h, s)
    text = f"{h}. {s}"
    good = r.score > 0 or bool(_GOOD.search(text))
    bad = r.score < 0 or bool(r.bad) or bool(_BAD.search(text))
    mood = "mixed" if good and bad else "good" if good else "bad" if bad else "neutral"
    return cats, mood


def coin_bars(days: int) -> dict:
    client = CryptoHistoricalDataClient(KEY, SECRET, raw_data=True)
    end = datetime.now(timezone.utc)
    raw = call(client.get_crypto_bars, CryptoBarsRequest(symbol_or_symbols=COINS + ["BTC/USD"],
                                                          timeframe=TimeFrame(5, TimeFrameUnit.Minute),
                                                          start=end - timedelta(days=days + 2), end=end))
    out = {}
    for sym, bl in raw.items():
        df = pd.DataFrame(bl)
        df["t"] = pd.to_datetime(df["t"], utc=True)
        df = df.set_index("t").sort_index()
        full = pd.date_range(df.index[0], df.index[-1], freq="5min")
        out[sym] = df.reindex(full).ffill()
    return out


def trade(o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, i: int) -> float:
    """Buy at bar i's open; +1.5% target / -2.5% stop (stop first on a tie); else sell after 24 h."""
    entry = o[i]
    j = min(i + 288, len(c) - 1)
    hit_s = np.flatnonzero(l[i:j + 1] <= entry * (1 - STOP))
    hit_t = np.flatnonzero(h[i:j + 1] >= entry * (1 + TARGET))
    s0 = hit_s[0] if len(hit_s) else 10**9
    t0 = hit_t[0] if len(hit_t) else 10**9
    if s0 == t0 == 10**9:
        return c[j] / entry - 1 - FEE
    return (-STOP if s0 <= t0 else TARGET) - FEE


def main():
    out_dir = sys.argv[1]
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 60
    os.makedirs(out_dir, exist_ok=True)
    items = fetch_news(days)
    bars = coin_bars(days)
    idx = bars[COINS[0]].index
    btc = bars["BTC/USD"]["c"]
    btc24 = btc / btc.shift(288) - 1

    # Normal drift: average forward move from every 5-minute bar in the period.
    base = {}
    for hz, n in HORIZONS.items():
        base[hz] = np.nanmean([(bars[c]["c"].shift(-n) / bars[c]["o"] - 1).mean() for c in COINS])
    base_trade = np.nanmean([np.mean([trade(bars[c]["o"].values, bars[c]["h"].values, bars[c]["l"].values,
                                            bars[c]["c"].values, i) for i in range(300, len(idx) - 300, 37)])
                             for c in COINS])

    rows = []
    for it in items:
        cats, mood = categorize(it)
        if not cats:
            continue
        t = news._when(it.get("created_at")) + timedelta(minutes=1)
        i = idx.searchsorted(pd.Timestamp(t).ceil("5min"))
        if i >= len(idx) - 288 or i < 288:
            continue
        r = dict(id=it.get("id"), t=t, headline=it.get("headline", ""), mood=mood, cats=cats,
                 btc24=btc24.iloc[i])
        for hz, n in HORIZONS.items():
            r[hz] = np.mean([bars[c]["c"].iloc[i + n] / bars[c]["o"].iloc[i] - 1 for c in COINS]) - base[hz]
        r["trade"] = np.mean([trade(bars[c]["o"].values, bars[c]["h"].values, bars[c]["l"].values,
                                    bars[c]["c"].values, i) for c in COINS])
        for c in COINS:   # each coin's own move, for coin-specific stories
            r[f"own24_{c[:-4]}"] = bars[c]["c"].iloc[i + 288] / bars[c]["o"].iloc[i] - 1 - base["24h"]
            r[f"owntrade_{c[:-4]}"] = trade(bars[c]["o"].values, bars[c]["h"].values, bars[c]["l"].values,
                                            bars[c]["c"].values, i)
        rows.append(r)
    df = pd.DataFrame(rows).sort_values("t")
    ex = df.explode("cats").rename(columns={"cats": "cat"})
    ex.drop(columns=[c for c in ex.columns if c.startswith("own")]).to_csv(
        os.path.join(out_dir, "crypto_news_events.csv"), index=False)
    print(f"stories with a crypto-relevant category: {len(df)}")
    report(ex, df, base, base_trade, out_dir, days, len(items))


def line(name: str, d: pd.DataFrame, cut, col: str = "trade") -> str:
    if len(d) < 8:
        return ""
    o, n = d[d.t <= cut], d[d.t > cut]
    hrs = d.t.dt.floor("h").nunique()
    return (f"| {name} | {len(d)} ({hrs} h) | {d['30m'].mean():+.2%} | {d['2h'].mean():+.2%} | {d['6h'].mean():+.2%} | "
            f"{d['24h'].mean():+.2%} | {d[col].mean():+.2%} ({(d[col] > 0).mean():.0%}) | "
            f"{o['24h'].mean():+.2%} / {n['24h'].mean():+.2%} |")


def report(ex: pd.DataFrame, df: pd.DataFrame, base: dict, base_trade: float, out_dir: str, days: int, total: int):
    cut = df.t.quantile(0.7)
    head = ["| Group | Stories (distinct hours) | 30 min | 2 h | 6 h | 24 h | Trade avg (wins) | 24 h: older / newer |",
            "|---|---|---|---|---|---|---|---|"]
    L = ["# Crypto news replay study", "",
         f"{total} stories in the last {days} days; {len(df)} touch crypto in some way. Moves are the average of "
         f"AVAX, DOT, LTC and XRP **minus their normal drift** over the same length of time (normal 24 h drift: "
         f"{base['24h']:+.2%}), so 0% means 'no different from any other moment'. 'Trade' is bought 1 minute after "
         f"the story, +1.5% target / -2.5% stop, sold after 24 h, 0.4% fees; a random-time trade averaged "
         f"{base_trade:+.2%}. Older/newer = the first 70% and last 30% of stories; a finding counts when both agree.", ""]
    L += ["### By category and mood", ""] + head
    for cat in sorted(ex.cat.unique()):
        for mood in ["good", "bad", "mixed", "neutral"]:
            s = line(f"{cat} · {mood}", ex[(ex.cat == cat) & (ex.mood == mood)], cut)
            if s:
                L.append(s)
    L.append("")
    L += ["### Only when the Bitcoin filter would allow buying (BTC 24 h above -1%)", ""] + head
    ok = ex[ex.btc24 > -0.01]
    for cat in sorted(ok.cat.unique()):
        for mood in ["good", "bad"]:
            s = line(f"{cat} · {mood}", ok[(ok.cat == cat) & (ok.mood == mood)], cut)
            if s:
                L.append(s)
    L.append("")
    L += ["### Coin's own news, that coin only", "", "| Coin · mood | Stories | Own 24 h (excess) | Own trade avg (wins) |",
          "|---|---|---|---|"]
    for base_c in COIN_NAMES:
        for mood in ["good", "bad", "neutral"]:
            d = df[df.cats.apply(lambda c: f"coin:{base_c}" in c) & (df.mood == mood)]
            if len(d) >= 5:
                L.append(f"| {base_c} · {mood} | {len(d)} | {d[f'own24_{base_c}'].mean():+.2%} | "
                         f"{d[f'owntrade_{base_c}'].mean():+.2%} ({(d[f'owntrade_{base_c}'] > 0).mean():.0%}) |")
    L.append("")
    L += ["### Stories per day by category", ""]
    per = ex.groupby("cat").size() / days
    L += [f"- {c}: {v:.1f} a day" for c, v in per.sort_values(ascending=False).items()] + [""]
    L += ["### Example headlines (crypto co. and macro)", ""]
    for cat in ["crypto co.", "macro", "etf flows", "coin:XRP"]:
        for _, r in ex[ex.cat == cat].drop_duplicates("headline").tail(4).iterrows():
            L.append(f"- [{cat}, {r.mood}] {r.headline[:110]} -> 24 h {r['24h']:+.2%}")
    with open(os.path.join(out_dir, "CRYPTO_NEWS.md"), "w") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
