# Crypto bot (paper trading, separate $100 accounts)

A separate bot that paper-trades crypto through Alpaca, 24/7, looking for a strategy with a
real edge. Same setup as the stock bot in `../trading`: **30 separate $100 accounts**
(C01-C30, fresh $100 start on Nov 7 2026), one trade at a time each, never more than $100 per trade (25% of the balance once
an account reaches $1,000). All results include a **0.25% fee per buy and per sell**.

## Strategy experiment (`strategies.py`)

| Group | Accounts | Idea | Exits |
|---|---|---|---|
| C1 Trend following | C01-C06 | price above its 50h average, 20h avg above 50h avg, up over 24h | -3% / +6% / 48h |
| C2 Dip buying | C07-C12 | 1-hour RSI below 30 | -3% / +3% / 24h |
| C3 Breakouts | C13-C18 | price breaks above its 24-hour high | -2.5% / +5% / 24h |
| C4 Momentum leaders | C19-C24 | the 3 coins up most over 24h (at least +2%) | -4% / +8% / 72h |
| C5 Buy & hold | C25-C30 | holds BTC, ETH, SOL (2 accounts each), never sells | benchmark |

Coins: BTC, ETH, SOL, DOGE, XRP, AVAX, LINK, LTC, BCH, DOT, UNI, AAVE, SHIB (USD pairs).

**What counts as an edge:** 30+ finished trades, a profit after fees, **and** a better return
than simply buying and holding (C5). `strategies.csv` answers this in its "Edge?" column.
To test a new idea, change a group in `strategies.py` and move `STRATEGY_START` in `config.py`.

## Where to see it

- Spreadsheet: `crypto/` folder on the **`trading-data`** branch (`strategies.csv`,
  `accounts.csv`, `trades.csv`, `open_trades.csv`).
- Journal: GitHub issue **"Crypto trade journal ($100 paper bot)"**, one comment per trade and
  a morning summary (from 7 AM ET) and an evening recap (from 8 PM ET) that @-mention the repo
  owner (email + push).

## How it runs

`.github/workflows/crypto-bot.yml` runs every 2 hours around the clock (~360 runs a month).
Each run checks exits, buys new signals, and updates the spreadsheet. It stops for the month
if the repo's Actions minutes reach 900 (the stock bot stops at 1,000; free tier is 2,000).
Orders are tagged `cb-...`, so the stock bot and the crypto bot never touch each other's trades.

Run on a PC: `pip install -r requirements.txt`, put your keys in `.env`, then
`python main.py once` / `status` / `sheet DIR`.
