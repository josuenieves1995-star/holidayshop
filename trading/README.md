# Trading AI Agents ($100 paper budget)

Two bots share a **$100 budget** inside an Alpaca **paper (fake money)** account and
make small $10 trades so they trade often and learn from the results.

- **Main agent** (`main.py`): a machine-learning model picks among 10 large stocks/ETFs
  (SPY, QQQ, AAPL, MSFT, NVDA, AMD, META, AMZN, TSLA, GOOGL). Up to 6 positions.
  Exits at -3% / +6% or after 5 trading days.
- **Penny agent** (`penny/`): a reinforcement-learning (DQN) agent trades the 20 most active
  stocks between $0.50 and $5 (funds and leveraged ETFs excluded). Up to 4 positions.
  Exits at -3% / +6%, when the model says sell, or after 3 trading days.

## How the $100 works

Every bot order is tagged (`tb-main-...` / `tb-penny-...`). Each run replays those orders to
rebuild the bots' cash and holdings, so the rest of the paper account (including anything you
trade yourself) is ignored. Small-account rules apply: at most 3 same-day buy-and-sell round
trips per 5 trading days. Buying pauses if the $100 drops below $60.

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

**Schedule:** a morning prep run at 13:07 UTC (9:07 AM ET in summer, 8:07 AM ET in winter)
scans penny stocks, retrains, and posts the briefing. Then trading runs every 30 minutes.

**Cost safety:** ~16 runs a weekday. Each run first checks the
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
