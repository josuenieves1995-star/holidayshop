# Trading AI Agents (paper trading, separate $100 accounts)

**Dec 14: news agent (A61-A84).** `news_agent.py` reads Alpaca's free news feed (Benzinga) every
minute and buys a stock on a story under 15 minutes old. `news.py` sorts headlines by keyword rules.

| Group | Accounts | Buys on | Exits (stop / target / days) |
|---|---|---|---|
| N1 | A61-A64 | any good headline about 1-3 stocks | -2% / +3% / 3 |
| N2 | A65-A68 | earnings beat or raised guidance | -3% / +6% / 3 |
| N3 | A69-A72 | analyst upgrade or price target raised | -2% / +4% / 3 |
| N4 | A73-A76 | deal or approval (buyout target, big contract, FDA) | -4% / +10% / 5 |
| N5 | A77-A80 | strong good news (2+ signals), stock up 1-8% today | -2% / +4% / 2 |
| N6 | A81-A84 | bounce: bad news (under 60 min) with the stock down 5%+ today | -4% / +6% / 3 |

No stocks under $3, nothing already up 10%+ today, each story used once per group.

**Dec 9: penny bot paused.** No new penny buys (A31-A42 sit in cash); it lost under every setting
tried (about -$710 all time). Open penny trades still exit normally. Switch: `PAUSED` in `penny/config.py`.

The bots trade an Alpaca **paper (fake money)** account split into **60 separate $100
accounts**: A31-A42 trade penny stocks, the rest (A01-A30, A43-A60) regular stocks (main bot). Each account makes one trade at a time with all of its money, but
**never more than $100 per trade** until it grows to $1,000. From then on a trade can use
25% of the account's balance (never less than $100). Every account keeps its own gains and losses, so you get many independent $100
track records to learn from.

- **Main agent** (`main.py`): a machine-learning model trained on 2 years of 30 large
  stocks/ETFs decides what to buy.
- **Penny agent** (`penny/`): a reinforcement-learning (DQN) agent picks among the 30 most
  active stocks between $0.50 and $5 (funds and leveraged ETFs excluded).

## Strategy experiment

The accounts are split into groups that trade with different rules (`strategies.py`). Each
buy signal is offered to every group that accepts it, so the groups' results compare their
rules on the same trades.

**Round 6 (from Dec 2):** built on the technical-analysis study (`analysis/README.md` on the
`trading-data` branch). Large stocks won after hard intraday sell-offs and big 5-day drops,
and lost when already up on the day. No indicator showed an edge for penny stocks, so the penny
batch shrinks to two groups and A43-A60 trade large-stock dips instead.

| Group | Accounts | Rules |
|---|---|---|
| M0 Stocks control | A01-A06 | old baseline, unfiltered: -2%/+3%/3 days |
| M1 Stocks deep intraday dip | A07-A12 | 5-minute RSI < 30 and not up today; -2%/+3%/3 days |
| M2 Same, wide exits | A13-A18 | same buys; -4%/+8%/3 days |
| M3 Stocks wide targets | A19-A24 | any buy after 10:30 AM; -3%/+8%/5 days |
| M4 Stocks oversold | A25-A30 | daily RSI < 35, after 10:30 AM; -3%/+6%/3 days |
| Q0 Penny control | A31-A36 | old baseline (model's top choice is BUY): -3%/+5%/2 days |
| Q1 Penny pullback | A37-A42 | 3-12% 5-day dip, after 10:30, also near-BUY picks; -3%/+5%/3 days |
| M5 Stocks deep dip, afternoon | A43-A48 | 5-minute RSI < 30, not up today, after 2 PM; -3%/+6%/3 days |
| M6 Stocks big 5-day drop | A49-A54 | 5-day move -20% to -12%, not up today; -3%/+6%/3 days |
| M7 Same, wide exits | A55-A60 | same buys; -3%/+8%/5 days |

All groups except the controls only buy when Alpaca can hold the stop loss and take profit
(whole shares), and the penny model can't sell for them.

Earlier rounds: round 4 (Nov 13) capped holds at 3 trading days after 10-day holds lost -7% to
-10% on overnight gaps, and added 12 cheaper large companies so $100 accounts can buy whole
shares. Round 2 (Nov 6) found pullbacks bought after 10:30 AM won 50-60%, against 25% overall;
quick scalps lost in every setting and were dropped.

`strategies.csv` ranks the groups; trust a result after ~30+ trades. To test a new idea, edit
a group in `strategies.py` and move `STRATEGY_START` in `config.py` forward.

## Building on the winners (`evolution.py`)

Every Monday's morning prep checks each batch (regular M0-M7, penny Q0-Q1) on its own. If a
batch's best group has **30+ finished trades** under its current rules and beats its control
(M0 / Q0), the batch's **weakest** group (15+ trades, unchanged
for 2+ weeks) copies the winner's rules with **one tweak**, in turn:
- a 1.5x higher take profit
- a 25% tighter stop
- buying only after 11:30 AM
- a narrower dip
- a 25% lower take profit

That group's ranking restarts that day. The controls never change, so improvement is always measured
against the old rules. Each check is posted on the trade journal issue. The rules are saved
in `evolution.json` on the `trading-data` branch and listed in its README.

## The spreadsheet

After every run the bot updates CSV files on the **`trading-data`** branch (GitHub shows them
as tables; they also open in Google Sheets or Excel):

- `strategies.csv`: the strategy groups ranked by profit, win rate and average gain per trade
- `accounts.csv`: one row per $100 account - strategy, balance, gain/loss, trades, win rate, status
- `trades.csv`: every finished trade - account, when and why it bought and sold, result
- `open_trades.csv`: trades still open and what they're worth now

## How the accounts are tracked

Every bot order is tagged with its account (`tb-main-buy-A07-...`). Each run replays those
orders to rebuild every account, so the rest of the paper account (including anything you
trade yourself) is ignored. The small-account day-trade limit is off while paper trading
(`MAX_DAY_TRADES` in `config.py`), so accounts can buy and sell the same day as often as needed.

**Stops and targets at Alpaca:** when a buy gets whole shares (almost always for penny stocks),
the stop loss and take profit are placed at Alpaca with it. Alpaca watches the price every
second and sells the moment either is hit, so stops no longer overshoot between the 30-minute
runs. The next run logs those sales and learns from them. Time-limit and model sells cancel
those orders first. Pricey stocks the $100 can't buy whole shares of are still checked every run.

## Trade journal and learning

- **GitHub issue "Trade journal ($100 paper bot)"**: one comment per buy and sell with the
  time, the reason, the plan (stop / target / time limit), and for sells the result.
  Subscribe to the issue for a phone notification on every trade.
- **Morning briefing** (before the open) and **end-of-day recap** (near the close) @-mention
  the repo owner, so GitHub emails and pushes them even without subscribing.
- `state/journal.csv`: one row per finished trade (entry + exit details) for analysis.
- **Learning:** the penny agent learns from every exit and retrains daily. The main agent
  adjusts its buy bar from its last 20 trades (pickier when losing, looser when winning).

## Cloud setup (already done if the bot is running)

1. Alpaca paper API keys saved as repo secrets `ALPACA_API_KEY` and `ALPACA_SECRET_KEY`.
2. `.github/workflows/trading-bot.yml` on the default branch.

**Schedule (weekdays, ET):** a Claude scheduled task starts the morning prep at 9:10 AM
(scan, retrain, briefing) and a trading run every 15 minutes from 9:40 AM to 3:55 PM.
GitHub's own schedule only runs a backup morning prep at 13:07 UTC.

**Cost safety:** ~26 runs a weekday (~820 minutes a month), plus the crypto bot's hourly runs
(~720). Each run first checks the market clock and this month's Actions minutes, and stops in
seconds if the market is closed. The stock bot stops entirely if the month reaches 1,800
minutes and crypto at 1,600, under GitHub's 2,000 free minutes. Each run has an 8-minute hard timeout.

Test anytime: Actions -> "Trading bot (paper)" -> Run workflow (tick "force" if the market is closed).
Pause: Actions -> "Trading bot (paper)" -> ... -> Disable workflow.

## Run on a Windows PC instead

```
pip install -r requirements.txt
copy .env.example .env      (then paste your keys into .env)
start.bat
```

Commands: `python main.py status | once | train | recap`,
`python -m penny.main status | once | train | scan`.

This is an experiment, not investment advice.

**Dec 15:** the main bot holds any one stock in at most 5 accounts at a time (`MAX_ACCOUNTS_PER_STOCK`). Once a stock reaches 5, the other groups take the next-best signal instead, so one bad day for one stock can't hit every account.

**Dec 18:** news accounts only buy when the headline names the tagged company (its name or ticker). The feed sometimes tags a US ticker on a foreign company with a similar name ("Polenergia" -> PEP, "Erste Group" -> EBS, "Allianz" -> ALV); 8 of the first 34 news trades were on the wrong company. Skipped tags are listed in the log.

**Dec 21 - news part 2 (A85-A96).** A 120-day replay of past headlines (analysis/news_study2.py, report analysis/NEWS2.md on the trading-data branch) found that buying after good news - upgrades, price-target raises, FDA approvals, contracts, buybacks - lost money on average, during market hours and overnight. Four ideas held up in both the older and newer part of the data; each gets three $100 accounts:

| Group | Accounts | Rule | Exit | Replay |
|---|---|---|---|---|
| N7 | A85-A87 | bad news during market hours, stock down 5%+ today, $5+ | -5% / +10%, up to 5 days | 114 trades, +1.16% avg |
| N8 | A88-A90 | any news during market hours, stock down 5%+ today, $5+ | -8% stop, no target, 3 days | 195 trades, +0.95% avg |
| N9 | A91-A93 | overnight news, stock opened 8%+ higher; buy 10:00 | -8% stop, sell before the close | 193 trades, +1.28% avg |
| N10 | A94-A96 | overnight good news, opened 3-15% higher; buy 10:00 | -3% / +6%, same day | 509 trades, +0.35% avg |

The news feed is now read in full each cycle (it used to stop at the newest 50 stories).
