# Crypto bot (paper trading, separate $100 accounts)

A separate bot that paper-trades crypto through Alpaca, 24/7, scalping for quick gains and
learning which rule earns the most. Same setup as the stock bot in `../trading`: **30 separate $100 accounts**
(C01-C30, fresh $100 start on Nov 7 2026), one trade at a time each, never more than $100 per trade (25% of the balance once
an account reaches $1,000). All results include a **0.25% fee per buy and per sell**.

## Scalping experiment (`strategies.py`, round 4 from Nov 13)

Every one of the 30 accounts is its own test: its own buy trigger (5-minute price bars) and
its own take profit / stop loss (after fees). The take profit waits at Alpaca and fills the
moment its price is reached; the stop is checked every hourly run. A 24-hour limit only frees
a stuck account.

Round 3 showed that a stop order waiting at Alpaca with a tight stop (-0.8% to -1.5% after
fees, only ~0.3%-1% below the buy price) caught normal price noise: 85 plays, 0 wins. Round 4
keeps the take profit at Alpaca for everyone and tests **how wide the stop should be**:

| Accounts | Buys when | Take profit / stop |
|---|---|---|
| C01-C08 Momentum | up 0.15% / 0.30% in 15 min, above its 1h average | +0.8%/-2%, +0.8%/-3%, +1.5%/-2.5%, +1.5%/-4% |
| C09-C24 Dip | 5-minute RSI below 25 / 30 / 35 / 40 (no buy if none) | same four pairs |
| C25-C30 Followers | copy the 1st-6th best account so far (3+ plays) | the copied account's |

The summary's "Stop width test" line compares the four stop widths. Fees are 0.5% a round
trip, so a +0.8% target needs about a 1.3% rise.

**Dec 14: news accounts C73-C84.** They read Alpaca's free news feed (Benzinga) every cycle and
buy on a good story under 30 minutes old: about the coin itself (C73-C76), about the crypto
market - Bitcoin, Ether, "crypto" (C77-C80), or a strong market story with 2+ good signals
(C81-C84). Headlines are sorted by keyword rules in `news.py` (earnings, analyst, deal, approval,
buyback, "trading higher"; bad news cancels). The Bitcoin market filter still applies.

**Dec 9:** C47-C54 (the tight-stop test, losing in every period) now run momentum 0.15%
specialists on DOT, LTC, AVAX and BCH with +1.0% or +1.5% targets and -2.0% stops.

**Market filter (Dec 3):** no account buys while Bitcoin is down more than 1% over 24 hours
or more than 1% in the last hour (measured from 5-minute bars, so a fast drop is caught within
a minute). Open trades keep their take profit and stop. Past buys made with BTC down >1% in 24h
lost $241 over 911 trades; on Dec 3 a 4% BTC drop cost $182 in one hour. Since Dec 4, once it
trips it stays on for at least 6 hours, then until BTC is above its price 24 hours earlier.

**Also since Dec 4:** no buys without a real signal (the old "closest coin" buys lost $187 in the
Dec 3-4 drop), and no momentum buys after a jump of more than 0.5% in 15 minutes.

Coins: XRP, AVAX, LTC, DOT (USD pairs; BCH dropped Dec 12, SOL Dec 7, DOGE Dec 2). The former BCH
specialists (C43-C46, C53-C54) trade AVAX and DOT together. BTC and ETH were dropped on Nov 23
(they move too little to reach the targets after fees); UNI, AAVE and LINK on Nov 13; SHIB on Nov 11.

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

**Dec 15:** the news accounts also match a coin by name in the headline (Avalanche, Polkadot, Litecoin, Ripple/XRP), not only by the feed's tag, and recognise crypto events the stock classifier misses (ETF approvals or inflows, partnerships, listings, mainnet/network upgrades, rallies, record highs). Hacks, exploits, delistings, outages, lawsuits and sell-offs count as bad news.

**Dec 19:** the crypto news accounts (C73-C84) were removed - news trading is for stocks only. They never traded (the free news feed carries almost no crypto news). The crypto bot is back to C01-C72.
