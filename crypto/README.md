# Crypto bot (paper trading, separate $100 accounts)

A separate bot that paper-trades crypto through Alpaca, 24/7, scalping for quick gains and
learning which rule earns the most. Same setup as the stock bot in `../trading`: **30 separate $100 accounts**
(C01-C30, fresh $100 start on Nov 7 2026), one trade at a time each, never more than $100 per trade (25% of the balance once
an account reaches $1,000). All results include a **0.25% fee per buy and per sell**.

## Scalping experiment (`strategies.py`, from Nov 7)

Every group buys on 5-minute price bars and exits on a **take profit** or a **stop loss**
(measured after fees). The take profit is placed at Alpaca right after the buy, so it fills
the moment the price gets there, even between runs. The stop is checked every hourly run
(Alpaca has no stop + target pair for crypto). A 24-hour limit only frees a stuck account.

| Group | Accounts | Buys when | Take profit / stop |
|---|---|---|---|
| X1 Momentum scalp | C01-C06 | up 0.3%+ in 15 min and above its 1-hour average | +0.8% / -0.8% |
| X2 Dip scalp | C07-C12 | 5-minute RSI below 30 | +0.8% / -1.0% |
| X3 Breakout scalp | C13-C18 | price breaks above its last-hour high | +1.0% / -0.8% |
| X4 Momentum, bigger target | C19-C24 | same as X1 | +1.5% / -1.2% |
| X5 Follow the best | C25-C30 | whichever rule (X1-X4) has the best average return over its last 20 trades | +1.0% / -1.0% |

Every group takes every coin its rule picks while it has an idle account, so there are as
many plays as possible. Fees are 0.5% a round trip, so a +0.8% target needs about a 1.3% rise.

Coins: BTC, ETH, SOL, DOGE, XRP, AVAX, LINK, LTC, BCH, DOT, UNI, AAVE, SHIB (USD pairs).
`strategies.csv` ranks the groups by average gain per trade; trust a result after 30+ trades.
To test a new idea, change a group in `strategies.py` and move `STRATEGY_START` in `config.py`.

## Where to see it

- Spreadsheet: `crypto/` folder on the **`trading-data`** branch (`strategies.csv`,
  `accounts.csv`, `trades.csv`, `open_trades.csv`).
- Journal: GitHub issue **"Crypto trade journal ($100 paper bot)"**, one comment per trade and
  a summary every 6 hours (1 AM, 7 AM, 1 PM, 7 PM ET) that @-mentions the repo owner. A Claude
  scheduled task pushes each summary to the phone.

## How it runs

A Claude scheduled task starts `.github/workflows/crypto-bot.yml` every hour at :17 around the
clock (~720 runs a month, about 1 billed minute each). GitHub's own hourly schedule skipped
most runs, so it's off. Each run logs take profits Alpaca filled, checks stops, buys new
signals, places their take profits, and updates the spreadsheet. It stops for the month if
the repo's Actions minutes reach 1,600 (the stock bot stops at 1,800; free tier is 2,000).
Orders are tagged `cb-...`, so the stock bot and the crypto bot never touch each other's trades.

Run on a PC: `pip install -r requirements.txt`, put your keys in `.env`, then
`python main.py once` / `status` / `sheet DIR`.
