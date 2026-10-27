# Trading AI Agents (paper trading, $100 per trade)

Two bots share a **$3,000 pool** inside an Alpaca **paper (fake money)** account and trade
**$100 per trade**, up to 30 trades at once, so they collect results quickly and learn from them.

- **Main agent** (`main.py`): a machine-learning model trained on 2 years of 30 large
  stocks/ETFs picks buys among those 30. Up to 15 positions.
  Exits at -2% / +3% or after 3 trading days.
- **Penny agent** (`penny/`): a reinforcement-learning (DQN) agent trades the 30 most active
  stocks between $0.50 and $5 (funds and leveraged ETFs excluded). Up to 15 positions.
  Exits at -3% / +5%, when the model says sell, or after 2 trading days.

## How the pool works

Every bot order is tagged (`tb-main-...` / `tb-penny-...`). Each run replays those orders to
rebuild the bots' cash and holdings, so the rest of the paper account (including anything you
trade yourself) is ignored. Small-account rules apply: at most 3 same-day buy-and-sell round
trips per 5 trading days. Buying pauses if the pool drops 40% (below $1,800).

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
