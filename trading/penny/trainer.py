"""
Daily retraining: simulates trading episodes on historical prices
so the RL agent learns from wins and losses before the market opens.
"""
from penny.rl_model import DQNAgent
from penny.config import RETRAIN_EPISODES, EPSILON_DECAY, STOP_LOSS_PCT, TAKE_PROFIT_PCT
from penny.features import fetch, all_states


def _load_symbol(symbol: str, days: int = 120):
    """Download once and precompute every state (was re-downloading every episode)."""
    df = fetch(symbol, days=days)
    if df.empty or len(df) < 30:
        return None
    return df["close"].astype(float).values, all_states(df)


def run_episode(agent: DQNAgent, closes, states) -> float:
    """One pass over a price history. Returns total reward (P&L in % points)."""
    entry = 0.0  # 0 = flat
    total = 0.0
    start, end = 20, len(closes) - 1

    for i in range(start, end):
        state, price = states[i], closes[i]
        action = agent.act(state, training=True)
        reward = 0.0

        if action == 1 and entry == 0.0:            # BUY
            entry = price
        elif action == 2 and entry > 0.0:           # SELL
            reward = (price - entry) / entry * 100
            entry = 0.0
        elif entry > 0.0:                            # auto stop-loss / take-profit
            pnl = (price - entry) / entry
            if pnl <= -STOP_LOSS_PCT or pnl >= TAKE_PROFIT_PCT:
                reward = pnl * 100
                entry = 0.0

        if entry > 0.0:
            reward -= 0.01                           # small cost for holding

        done = i == end - 1
        if done and entry > 0.0:                     # force close at the end
            reward += (closes[end] - entry) / entry * 100
            entry = 0.0

        agent.remember(state, action, reward, states[i + 1], done)
        agent.learn()
        total += reward

    return total


def daily_retrain(agent: DQNAgent, symbols: list[str]):
    print(f"[Trainer] Daily retrain - {RETRAIN_EPISODES} episodes across {len(symbols)} symbols")
    data = {s: d for s in symbols if (d := _load_symbol(s)) is not None}
    if not data:
        print("[Trainer] No price data - skipping retrain.")
        return

    names = list(data)
    rewards = []
    for ep in range(RETRAIN_EPISODES):
        closes, states = data[names[ep % len(names)]]
        r = run_episode(agent, closes, states)
        agent.decay_epsilon(EPSILON_DECAY)
        agent.episode_rewards.append(r)
        rewards.append(r)
        if (ep + 1) % 50 == 0:
            recent = rewards[-50:]
            print(f"  Episode {ep + 1}/{RETRAIN_EPISODES} | avg reward {sum(recent) / len(recent):.2f} "
                  f"| epsilon {agent.epsilon:.3f}")

    agent.save()
    print(f"[Trainer] Done. Avg episode reward: {sum(rewards) / len(rewards):.2f}")
