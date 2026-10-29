# Trading AI Agents (paper trading, separate $100 accounts)

The bots trade an Alpaca **paper (fake money)** account split into **60 separate $100
accounts** (A01-A60). Each account makes one trade at a time with all of its money, but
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

| Group | Accounts | Rules |
|---|---|---|
| S1 Baseline | A01-A06 | stocks -2%/+3%/3 days, penny -3%/+5%/2 days |
| S2 Wide exits | A07-A12 | stocks -4%/+8%/5 days, penny -6%/+10%/5 days |
| S3 Quick scalps | A13-A18 | stocks -1%/+1.5%, penny -1.5%/+2.5%, sold the same day |
| S4 Oversold only | A19-A24 | baseline exits, buys only when RSI < 35 |
| S5 Penny, no model sell | A25-A30 | penny only, baseline exits, the model can't trigger sells |
| **Swing** W1 Swing trend | A31-A35 | stocks -5%/+10%, hold up to 10 days |
| W2 Swing pullback | A36-A40 | stocks, only when RSI < 35, -5%/+8%, up to 10 days |
| W3 Swing penny | A41-A45 | penny -8%/+15%, up to 7 days, the model can't trigger sells |
| **Fast** F1 Fast momentum | A46-A50 | above today's VWAP and up 0.3%+ in 15 min; -0.4%/+0.6%, max 60 min |
| F2 Fast dip bounce | A51-A55 | 5-minute RSI below 30; -0.4%/+0.6%, max 60 min |
| F3 Fast penny momentum | A56-A60 | penny up 1%+ in 15 min on 1.2x volume; -1.5%/+2%, max 60 min |

Fast groups (`fast.py`) buy whole shares with **bracket orders**: Alpaca itself sells within
seconds of the target or stop price, between runs. Trades still open after 60 minutes (or in
the last 15 minutes of the day) are sold at the next 30-minute run. Because bracket orders
need whole shares, fast accounts can only trade stocks priced under their balance (~$100).

Groups shared by both bots give each bot 3 of their 6 accounts. `strategies.csv` ranks the
groups; trust a result after ~30+ trades. To test a new idea, edit a group in `strategies.py`
and move `STRATEGY_START` in `config.py` forward.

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
(scan, retrain, briefing) and a trading run every 30 minutes from 9:40 AM to 3:40 PM.
GitHub's own schedule only runs a backup morning prep at 13:07 UTC.

**Cost safety:** ~14 runs a weekday. Each run first checks the
market clock and this month's Actions minutes, and stops in seconds if the market is closed.
It also stops entirely if the month reaches 1,000 minutes, half of GitHub's 2,000 free
minutes. Each run has an 8-minute hard timeout.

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
