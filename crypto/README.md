# Crypto bot (paper trading, separate $100 accounts)

A separate bot that paper-trades crypto through Alpaca, 24/7, scalping for quick gains and
learning which rule earns the most. Same setup as the stock bot in `../trading`: **30 separate $100 accounts**
(C01-C30, fresh $100 start on Nov 7 2026), one trade at a time each, never more than $100 per trade (25% of the balance once
an account reaches $1,000). All results include a **0.25% fee per buy and per sell**.

## Scalping experiment (`strategies.py`, round 3 from Nov 11)

Every one of the 30 accounts is its own test, with its own buy trigger (5-minute price bars)
and its own take profit / stop loss (after fees). Round 2 (690 plays) showed stops checked
only hourly overshot to about -2%, Breakout was the worst rule (36% wins), Dip the best, and
SHIB never hit a target - so round 3 drops Breakout and SHIB and tests where the exit waits:

| Accounts | Buys when | Take profit / stop | Waiting at Alpaca |
|---|---|---|---|
| C01-C04 Momentum | up 0.15% / 0.30% in 15 min, above its 1h average | +0.8%/-0.8%, +1.5%/-1.2% | take profit |
| C05-C08 Momentum | same | same | stop loss |
| C09-C16 Dip | 5-minute RSI below 25 / 30 / 35 / 40 | +0.8%/-1.0%, +1.5%/-1.5% | take profit |
| C17-C24 Dip | same | same | stop loss |
| C25-C30 Followers | copy the 1st-6th best account so far (3+ plays) | the copied account's | the copied account's |

The exit waiting at Alpaca fills the moment its price is reached; the other one is checked
every hourly run. A 24-hour limit only frees a stuck account. Dip accounts buy the closest
coin when nothing triggers (marked "trigger not met"); Momentum accounts only buy on a signal.
Fees are 0.5% a round trip, so a +0.8% target needs about a 1.3% rise. The summary's
"Exit test" line compares the two halves.

Coins: BTC, ETH, SOL, DOGE, XRP, AVAX, LINK, LTC, BCH, DOT, UNI, AAVE (USD pairs).

## Where to see it

- Spreadsheet: `crypto/` folder on the **`trading-data`** branch (`strategies.csv`,
  `accounts.csv`, `trades.csv`, `open_trades.csv`).
- Journal: GitHub issue **"Crypto trade journal ($100 paper bot)"**, one comment per trade.
- Summaries: posted on the stock bot's **"Trade journal ($100 paper bot)"** issue every 6 hours
  (1 AM, 7 AM, 1 PM, 7 PM ET), in the same style as the stock end-of-day post.

## How it runs

A Claude scheduled task starts `.github/workflows/crypto-bot.yml` every hour at :17 around the
clock (~720 runs a month, about 1 billed minute each). GitHub's own hourly schedule skipped
most runs, so it's off. Each run logs take profits Alpaca filled, checks stops, buys new
signals, places their take profits, and updates the spreadsheet. It stops for the month if
the repo's Actions minutes reach 1,600 (the stock bot stops at 1,800; free tier is 2,000).
Orders are tagged `cb-...`, so the stock bot and the crypto bot never touch each other's trades.

Run on a PC: `pip install -r requirements.txt`, put your keys in `.env`, then
`python main.py once` / `status` / `sheet DIR`.
