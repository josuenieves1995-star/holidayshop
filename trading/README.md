# Trading AI Agents (paper trading)

Two bots that trade an **Alpaca paper (fake money) account**:

- **Main agent** (`main.py`): a machine-learning model picks among 10 large stocks/ETFs
  (SPY, QQQ, AAPL, MSFT, NVDA, AMD, META, AMZN, TSLA, GOOGL). Buys 10% of the portfolio
  per trade, up to 5 positions, exits at -3% / +6%.
- **Penny agent** (`penny/`): a reinforcement-learning (DQN) agent trades the 20 most
  active stocks between $0.50 and $5. 5% per trade, up to 2 positions, exits at -3% / +6%.

Both stop buying if the account is down 4-5% since yesterday's close.

## Run it in the cloud (no PC needed) and watch from your phone

The workflow in `.github/workflows/trading-bot.yml` runs both agents on GitHub's
servers every 15 minutes on weekdays.

1. **Get paper API keys.** On your phone, open https://app.alpaca.markets, switch to
   **Paper Trading**, and generate API keys. (If your old keys were ever shared, make new ones.)
2. **Add them to GitHub.** Repo -> Settings -> Secrets and variables -> Actions ->
   New repository secret. Add `ALPACA_API_KEY` and `ALPACA_SECRET_KEY`.
3. **Merge this branch into `main`.** GitHub only runs scheduled workflows from the
   default branch.
4. **Test it.** Repo -> Actions -> "Trading bot (paper)" -> Run workflow. The first run
   takes a few minutes (it trains both models).

**Watching it:**
- **Trades and portfolio:** https://app.alpaca.markets (paper account) in your phone browser.
- **What the bot was thinking:** GitHub app -> this repo -> Actions -> latest run. Each run's
  summary lists every decision and the account balance.

To pause it: Actions -> "Trading bot (paper)" -> ... -> Disable workflow.

The workflow always forces `ALPACA_MODE=paper`. Live trading only works on a PC with
`ALPACA_MODE=live` **and** `ALLOW_LIVE_TRADING=yes` set.

## Run it on a Windows PC instead

```
pip install -r requirements.txt
copy .env.example .env      (then paste your keys into .env)
start.bat
```

Other commands: `python main.py status | once | train`, `python -m penny.main status | once | train | scan`.

## Notes

- The main model only buys if it tests better than guessing (`REQUIRE_MODEL_EDGE` in
  `config.py`). If the logs say "no edge", that's the bot protecting you, not a bug.
- Models, logs and `trades.csv` live in `state/` (on GitHub, carried between runs by the cache).
- This is an experiment, not investment advice. Paper trade for a long time before even
  thinking about real money.
