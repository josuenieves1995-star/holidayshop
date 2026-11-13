# Trading AI Agents (paper trading, separate $100 accounts)

The bots trade an Alpaca **paper (fake money)** account split into **30 separate $100
accounts** (A01-A30). Each account makes one trade at a time with all of its money, but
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

**Round 4 (from Nov 13):** P1-P4 only buy when Alpaca can hold the stop loss and take
profit (whole shares), and the penny model can't sell. They hold **at most 3 trading days**
(round 3's 10-day holds lost -7% to -10% on overnight gaps). The main bot's list now includes
12 cheaper large companies (F, T, PFE, VZ, KO, CSCO, KMI, HPE, CMCSA, SOFI, CCL, NU) so the $100
accounts can buy whole shares. C0 keeps the old rules.

Round 2 (from Nov 6) is built on the first ~300 trades. Pullbacks bought after 10:30 AM won
50-60%, against 25% overall. Quick scalps lost in every setting and were dropped.

| Group | Accounts | Rules |
|---|---|---|
| C0 Control | A01-A06 | the old baseline, unfiltered, to measure any improvement against |
| P1 Pullback | A07-A12 | buys only after a 3-12% 5-day dip, after 10:30 AM; baseline exits |
| P2 Pullback, wide exits | A13-A18 | same buys; stocks -4%/+8%/5 days, penny -6%/+10%/5 days |
| P3 Penny pullback, low score | A19-A24 | penny only: pullback + model only mildly sure (margin < 0.3), after 10:30; wide exits |
| P4 Penny low score | A25-A30 | penny only: margin < 0.3, 5-day move -20% to +5%, after 10:30; baseline exits, model can't sell |

Baseline exits: stocks -2%/+3%/3 days, penny -3%/+5%/2 days.

Groups shared by both bots give each bot 3 of their 6 accounts. `strategies.csv` ranks the
groups; trust a result after ~30+ trades. To test a new idea, edit a group in `strategies.py`
and move `STRATEGY_START` in `config.py` forward.

## Building on the winners (`evolution.py`)

Every Monday's morning prep checks the groups. If the best P group has **30+ finished trades**
under its current rules and beats the control (C0), the **weakest** P group (15+ trades, unchanged
for 2+ weeks) copies the winner's rules with **one tweak**, in turn:
- a 1.5x higher take profit
- a 25% tighter stop
- buying only after 11:30 AM
- a narrower dip
- a 25% lower take profit

That group's ranking restarts that day. C0 never changes, so improvement is always measured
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
