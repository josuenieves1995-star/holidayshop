# Trading AI Agents (paper trading, separate $100 accounts)

The bots trade an Alpaca **paper (fake money)** account split into **30 separate $100
accounts** (A01-A30). Each account makes one trade at a time with all of its money, but
**never more than $100 per trade** until it grows to $1,000. From then on a trade can use
25% of the account's balance (never less than $100). Every account keeps its own gains and losses, so you get many independent $100
track records to learn from.

- **Main agent** (`main.py`): a machine-learning model trained on 2 years of 30 large
  stocks/ETFs. Up to 15 open trades. Exits at -2% / +3% or after 3 trading days.
- **Penny agent** (`penny/`): a reinforcement-learning (DQN) agent trades the 30 most active
  stocks between $0.50 and $5 (funds and leveraged ETFs excluded). Up to 15 open trades.
  Exits at -3% / +5%, when the model says sell, or after 2 trading days.

## The spreadsheet

After every run the bot updates CSV files on the **`trading-data`** branch (GitHub shows them
as tables; they also open in Google Sheets or Excel):

- `accounts.csv`: one row per $100 account - balance, gain/loss, trades, win rate, status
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
