# Crypto bot (paper trading, separate $100 accounts)

A separate bot that paper-trades crypto through Alpaca, 24/7, scalping for quick gains and
learning which rule earns the most. Same setup as the stock bot in `../trading`: **30 separate $100 accounts**
(C01-C30, fresh $100 start on Nov 7 2026), one trade at a time each, never more than $100 per trade (25% of the balance once
an account reaches $1,000). All results include a **0.25% fee per buy and per sell**.

## Scalping experiment (`strategies.py`, from Nov 8)

Every one of the 30 accounts is its own test, with its own buy trigger (5-minute price bars)
and its own take profit / stop loss (after fees). The take profit is placed at Alpaca right
after the buy, so it fills the moment the price gets there. The stop is checked every hourly
run (Alpaca has no stop + target pair for crypto). A 24-hour limit only frees a stuck account.

| Accounts | Trigger levels | Take profit / stop |
|---|---|---|
| C01-C04, C05-C08 Momentum | up 0.10% / 0.15% / 0.20% / 0.30% in 15 min, above its 1h average | +0.8%/-0.8%, then +1.5%/-1.2% |
| C09-C12, C13-C16 Dip | 5-minute RSI below 25 / 30 / 35 / 40 | +0.8%/-1.0%, then +1.5%/-1.5% |
| C17-C20, C21-C24 Breakout | 0.0% / 0.1% / 0.2% / 0.3% above its last-hour high | +1.0%/-0.8%, then +1.5%/-1.2% |
| C25-C30 Followers | C25 copies the best account so far (3+ plays), C26 the 2nd best, ... C30 the 6th | the copied account's |

Every idle account buys on every run: the coin that meets its trigger if one does, otherwise
the coin closest to its trigger (marked "trigger not met" in the journal, so the two can be
compared). Accounts with the same rule spread across different coins.

Fees are 0.5% a round trip, so a +0.8% target needs about a 1.3% rise. The summary and
`accounts.csv` list every account; `strategies.csv` ranks them by average gain per play.
To test new levels, edit `strategies.py` and move `STRATEGY_START` in `config.py`.

## Where to see it

- Spreadsheet: `crypto/` folder on the **`trading-data`** branch (`strategies.csv`,
  `accounts.csv`, `trades.csv`, `open_trades.csv`).
- Journal: GitHub issue **"Crypto trade journal ($100 paper bot)"**, one comment per trade.
- Summaries: GitHub issue **"Crypto summaries ($100 paper bot)"**, a summary every 6 hours
  (1 AM, 7 AM, 1 PM, 7 PM ET) that @-mentions the repo owner. Subscribe to it for notifications.

## How it runs

A Claude scheduled task starts `.github/workflows/crypto-bot.yml` every hour at :17 around the
clock (~720 runs a month, about 1 billed minute each). GitHub's own hourly schedule skipped
most runs, so it's off. Each run logs take profits Alpaca filled, checks stops, buys new
signals, places their take profits, and updates the spreadsheet. It stops for the month if
the repo's Actions minutes reach 1,600 (the stock bot stops at 1,800; free tier is 2,000).
Orders are tagged `cb-...`, so the stock bot and the crypto bot never touch each other's trades.

Run on a PC: `pip install -r requirements.txt`, put your keys in `.env`, then
`python main.py once` / `status` / `sheet DIR`.
