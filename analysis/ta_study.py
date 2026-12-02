"""
Technical-analysis study of every finished trade (runs in GitHub Actions, read-only).

For each trade it rebuilds the chart as it looked at the moment of the buy (only bars that
had already closed) and measures ~20 indicators: trend, momentum, volatility, volume and the
overall market's direction. Then, for each indicator, it splits the trades into five equal
groups (quintiles) from low to high and shows wins / average gain per group, so you can see
which conditions came before winners and which before losers.

A shallow decision tree is trained on the OLDER 70% of trades and scored on the NEWER 30%:
a rule only counts if it also held on trades it never saw.

    python analysis/ta_study.py DATA_DIR OUT_DIR

DATA_DIR holds trades.csv and crypto/trades.csv (the trading-data branch).
Writes OUT_DIR/README.md (the report) plus crypto_features.csv / stock_features.csv.
"""
import os
import sys
from datetime import timedelta, timezone

import numpy as np
import pandas as pd
from alpaca.data.historical import CryptoHistoricalDataClient, StockHistoricalDataClient
from alpaca.data.requests import CryptoBarsRequest, StockBarsRequest
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

ET = "America/New_York"
KEY, SECRET = os.environ["ALPACA_API_KEY"], os.environ["ALPACA_SECRET_KEY"]


# ----------------------------------------------------------------------------- indicators
def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, 1e-12))


def atr_pct(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["c"].shift()
    tr = pd.concat([df["h"] - df["l"], (df["h"] - pc).abs(), (df["l"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean() / df["c"] * 100


def pct_b(close: pd.Series, n: int = 20) -> pd.Series:
    m, s = close.rolling(n).mean(), close.rolling(n).std()
    return (close - (m - 2 * s)) / (4 * s).replace(0, np.nan)


def macd_hist_pct(close: pd.Series) -> pd.Series:
    macd = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    return (macd - macd.ewm(span=9, adjust=False).mean()) / close * 100


def _frame(raw: dict) -> dict:
    out = {}
    for sym, bars in (raw or {}).items():
        if not bars:
            continue
        df = pd.DataFrame(bars)
        df["t"] = pd.to_datetime(df["t"], utc=True)
        out[sym] = df.set_index("t").sort_index()[["o", "h", "l", "c", "v"]].astype(float)
    return out


# ----------------------------------------------------------------------------- crypto
def crypto_features(trades: pd.DataFrame) -> pd.DataFrame:
    client = CryptoHistoricalDataClient(KEY, SECRET, raw_data=True)
    start = trades["t"].min() - timedelta(days=3)
    end = trades["t"].max() + timedelta(hours=1)
    syms = sorted(set(trades["Coin"]) | {"BTC/USD"})
    bars = {}
    day = start
    while day < end:   # one week at a time keeps each response small
        nxt = min(day + timedelta(days=7), end)
        raw = client.get_crypto_bars(CryptoBarsRequest(
            symbol_or_symbols=syms, timeframe=TimeFrame(5, TimeFrameUnit.Minute), start=day, end=nxt))
        for sym, df in _frame(raw).items():
            bars[sym] = pd.concat([bars[sym], df]) if sym in bars else df
        day = nxt
    ind = {}
    for sym, df in bars.items():
        df = df[~df.index.duplicated()].sort_index()
        c = df["c"]
        h1 = df.resample("1h").agg({"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}).dropna()
        x = pd.DataFrame(index=df.index)
        x["rsi_5m"] = rsi(c)
        x["ret_15m_%"] = c.pct_change(3) * 100
        x["ret_1h_%"] = c.pct_change(12) * 100
        x["ret_4h_%"] = c.pct_change(48) * 100
        x["ret_24h_%"] = c.pct_change(288) * 100
        x["bollinger_%b_5m"] = pct_b(c)
        x["atr_5m_%"] = atr_pct(df)
        x["macd_hist_5m_%"] = macd_hist_pct(c)
        x["ema12_vs_ema48_%"] = (c.ewm(span=12, adjust=False).mean() / c.ewm(span=48, adjust=False).mean() - 1) * 100
        x["volume_vs_24h_avg"] = df["v"].rolling(3).sum() / (df["v"].rolling(288).mean() * 3)
        x["below_24h_high_%"] = (c / df["h"].rolling(288).max() - 1) * 100
        x["above_24h_low_%"] = (c / df["l"].rolling(288).min() - 1) * 100
        hx = pd.DataFrame(index=h1.index)
        hx["rsi_1h"] = rsi(h1["c"])
        hx["price_vs_ema20_1h_%"] = (h1["c"] / h1["c"].ewm(span=20, adjust=False).mean() - 1) * 100
        hx["ema20_1h_slope_%"] = h1["c"].ewm(span=20, adjust=False).mean().pct_change(4) * 100
        # an hourly bar is only known once it has closed: label it with its close time
        hx.index = hx.index + timedelta(hours=1)
        x = pd.merge_asof(x.sort_index(), hx.sort_index(), left_index=True, right_index=True)
        x.index = x.index + timedelta(minutes=5)   # a 5-min bar is known at its close
        ind[sym] = x
    btc = ind.get("BTC/USD")
    rows = []
    for _, t in trades.iterrows():
        x = ind.get(t["Coin"])
        if x is None:
            continue
        before = x.loc[:t["t"]]
        if before.empty:
            continue
        f = before.iloc[-1].to_dict()
        if btc is not None and not btc.loc[:t["t"]].empty:
            b = btc.loc[:t["t"]].iloc[-1]
            f["btc_ret_4h_%"], f["btc_ret_24h_%"] = b["ret_4h_%"], b["ret_24h_%"]
        f["hour_et"] = t["t"].tz_convert(ET).hour
        rows.append({**t.to_dict(), **f})
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------- stocks
def stock_features(trades: pd.DataFrame) -> pd.DataFrame:
    client = StockHistoricalDataClient(KEY, SECRET, raw_data=True)
    syms = sorted(set(trades["Symbol"]) | {"SPY"})
    start = trades["t"].min() - timedelta(days=330)
    end = trades["t"].max() + timedelta(days=1)
    daily, intraday = {}, {}
    for i in range(0, len(syms), 50):
        chunk = syms[i:i + 50]
        try:
            daily.update(_frame(client.get_stock_bars(StockBarsRequest(
                symbol_or_symbols=chunk, timeframe=TimeFrame.Day, start=start, end=end, feed="iex"))))
            intraday.update(_frame(client.get_stock_bars(StockBarsRequest(
                symbol_or_symbols=chunk, timeframe=TimeFrame(5, TimeFrameUnit.Minute),
                start=trades["t"].min() - timedelta(days=1), end=end, feed="iex"))))
        except Exception as e:
            print(f"(stock bars {chunk[0]}..: {e})")
    dind = {}
    for sym, df in daily.items():
        c = df["c"]
        x = pd.DataFrame(index=df.index.tz_convert(ET).date)
        x["rsi_daily"] = rsi(c).values
        x["vs_sma20_%"] = ((c / c.rolling(20).mean() - 1) * 100).values
        x["vs_sma50_%"] = ((c / c.rolling(50).mean() - 1) * 100).values
        x["vs_sma200_%"] = ((c / c.rolling(200).mean() - 1) * 100).values
        x["ret_5d_%"] = (c.pct_change(5) * 100).values
        x["ret_20d_%"] = (c.pct_change(20) * 100).values
        x["atr_daily_%"] = atr_pct(df).values
        x["bollinger_%b_daily"] = pct_b(c).values
        x["volume_vs_20d_avg"] = (df["v"] / df["v"].rolling(20).mean()).values
        x["prev_close"] = c.values
        dind[sym] = x
    spy = dind.get("SPY")
    rows = []
    for _, t in trades.iterrows():
        d = dind.get(t["Symbol"])
        day = t["t"].tz_convert(ET).date()
        if d is None:
            continue
        prior = d[d.index < day]   # daily values from the day BEFORE the buy (known at the open)
        if prior.empty:
            continue
        f = prior.iloc[-1].to_dict()
        prev_close = f.pop("prev_close")
        bars = intraday.get(t["Symbol"])
        if bars is not None:
            today = bars[(bars.index.tz_convert(ET).date == day) & (bars.index + timedelta(minutes=5) <= t["t"])]
            if not today.empty:
                f["gap_open_%"] = (today["o"].iloc[0] / prev_close - 1) * 100
                f["move_since_open_%"] = (today["c"].iloc[-1] / today["o"].iloc[0] - 1) * 100
                f["move_today_%"] = (today["c"].iloc[-1] / prev_close - 1) * 100
                f["rsi_5m_intraday"] = rsi(bars.loc[:today.index[-1], "c"]).iloc[-1]
        if spy is not None:
            sp = spy[spy.index < day]
            if not sp.empty:
                f["spy_ret_5d_%"], f["spy_vs_sma50_%"] = sp["ret_5d_%"].iloc[-1], sp["vs_sma50_%"].iloc[-1]
        t_et = t["t"].tz_convert(ET)
        f["hour_et"] = t_et.hour + t_et.minute / 60
        rows.append({**t.to_dict(), **f})
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------- report
OUTCOME = {"Gain/Loss %", "Gain/Loss $", "win", "pct", "Held (hours)", "Account balance after", "$ out", "$ in"}


def quintile_table(df: pd.DataFrame, feat: str) -> tuple[float, list[str]]:
    s = df[[feat, "pct", "win", "Gain/Loss $"]].dropna()
    if len(s) < 50 or s[feat].nunique() < 5:
        return 0.0, []
    s = s.assign(q=pd.qcut(s[feat], 5, duplicates="drop"))
    g = s.groupby("q", observed=True).agg(n=("pct", "size"), lo=(feat, "min"), hi=(feat, "max"),
                                         wins=("win", "mean"), avg=("pct", "mean"), usd=("Gain/Loss $", "sum"))
    spread = g["avg"].max() - g["avg"].min()
    lines = [f"| {r.lo:.2f} to {r.hi:.2f} | {r.n} | {r.wins:.0%} | {r.avg:+.2f}% | ${r.usd:+.2f} |"
             for r in g.itertuples()]
    return spread, lines


def tree_rules(df: pd.DataFrame, feats: list[str]) -> list[str]:
    try:
        from sklearn.tree import DecisionTreeClassifier, export_text
    except ImportError:
        return ["(scikit-learn not installed)"]
    d = df.sort_values("t").dropna(subset=["pct"])
    X = d[feats].astype(float)
    X = X.fillna(X.median())
    y = d["win"].astype(int)
    cut = int(len(d) * 0.7)
    if cut < 80 or len(d) - cut < 35:
        return ["(not enough trades for an honest train/test split)"]
    m = DecisionTreeClassifier(max_depth=3, min_samples_leaf=max(30, len(d) // 30), random_state=0)
    m.fit(X.iloc[:cut], y.iloc[:cut])
    test = d.iloc[cut:].assign(leaf=m.apply(X.iloc[cut:]), pred=m.predict_proba(X.iloc[cut:])[:, 1])
    out = ["Rules learned on the older 70% of trades:", "```", export_text(m, feature_names=feats), "```",
           f"Checked on the newer {len(test)} trades (never seen while learning):", "",
           "| Predicted win chance | Trades | Actual wins | Avg gain |", "|---|---|---|---|"]
    for lo, hi in ((0, 0.6), (0.6, 0.75), (0.75, 0.85), (0.85, 1.01)):
        g = test[(test.pred >= lo) & (test.pred < hi)]
        if len(g):
            out.append(f"| {lo:.0%}-{min(hi, 1):.0%} | {len(g)} | {g.win.mean():.0%} | {g.pct.mean():+.2f}% |")
    imp = sorted(zip(m.feature_importances_, feats), reverse=True)
    out += ["", "Most useful indicators to the tree: " + ", ".join(f"{f} ({w:.0%})" for w, f in imp if w > 0.02)]
    return out


def section(title: str, df: pd.DataFrame, note: str) -> list[str]:
    if df.empty:
        return [f"## {title}", "", "No trades with chart data.", ""]
    feats = [c for c in df.columns if c not in OUTCOME and c != "t" and df[c].dtype.kind in "fi"
             and df[c].notna().mean() > 0.5]
    lines = [f"## {title}", "", note, "",
             f"{len(df)} trades, {df.win.mean():.0%} wins, {df.pct.mean():+.2f}% average, "
             f"${df['Gain/Loss $'].sum():+.2f} total.", "",
             "Each indicator splits the trades into 5 equal groups, low to high. The biggest "
             "difference between the best and worst group is listed first.", ""]
    tables = sorted(((quintile_table(df, f), f) for f in feats), key=lambda x: -x[0][0])
    for (spread, rows), f in tables:
        if not rows:
            continue
        lines += [f"### {f} (best vs worst group: {spread:.2f} points)", "",
                  "| Range | Trades | Wins | Avg gain | Total |", "|---|---|---|---|---|", *rows, ""]
    lines += ["### Decision tree (combinations of indicators)", ""] + tree_rules(df, feats) + [""]
    return lines


def load(path: str, price_col: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["t"] = pd.to_datetime(df["Bought"], format="%Y-%m-%d %I:%M %p").dt.tz_localize(ET).dt.tz_convert(timezone.utc)
    df["pct"] = df["Gain/Loss %"].astype(str).str.rstrip("%").astype(float)
    df["win"] = df["Gain/Loss $"] > 0
    return df


def main():
    data, out = sys.argv[1], sys.argv[2]
    os.makedirs(out, exist_ok=True)
    report = ["# Technical-analysis study", "",
              "Every finished trade, with the chart rebuilt as it looked at the moment of the buy "
              "(only bars that had already closed). Read-only: this changes nothing in the bots.", ""]
    ct = load(os.path.join(data, "crypto", "trades.csv"), "Coin")
    ct = ct[ct["t"] >= pd.Timestamp("2026-11-13", tz=timezone.utc)]
    cf = crypto_features(ct)
    cf.to_csv(os.path.join(out, "crypto_features.csv"), index=False)
    keep = cf[~cf["Coin"].isin(["BTC/USD", "ETH/USD", "DOGE/USD", "UNI/USD", "AAVE/USD", "LINK/USD"])]
    report += section("Crypto (coins still traded, since Nov 13)", keep,
                      "SOL, XRP, AVAX, LTC, BCH and DOT: dropped coins are left out so they don't hide "
                      "what works on the coins the bot trades now.")
    st = load(os.path.join(data, "trades.csv"), "Symbol")
    sf = stock_features(st)
    sf.to_csv(os.path.join(out, "stock_features.csv"), index=False)
    for bot, label in (("main", "Main stock bot (large stocks)"), ("penny", "Penny stock bot")):
        report += section(label, sf[sf["Bot"] == bot] if not sf.empty else sf, "All trades since Oct 26.")
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(report) + "\n")
    print("\n".join(report[:60]))


if __name__ == "__main__":
    main()
