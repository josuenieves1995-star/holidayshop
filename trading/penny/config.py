import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import (  # noqa: E402  reuse parent credentials and state folder
    ALPACA_API_KEY, ALPACA_SECRET_KEY, ALPACA_MODE, PAPER, STATE_DIR, WATCHLIST as MAIN_WATCHLIST,
)

# Penny stock criteria
MIN_PRICE = 0.50
MAX_PRICE = 5.0
MIN_VOLUME = 500_000       # shares traded in the latest daily bar
TOP_N_STOCKS = 30          # trade the top N by volume each day

# Exits per strategy group live in strategies.py. These are the baseline penny exits,
# also used by the daily training simulation.
STOP_LOSS_PCT = 0.03       # 3% stop loss
TAKE_PROFIT_PCT = 0.05     # 5% take profit
NO_NEW_ENTRIES_BEFORE_CLOSE_MIN = 15
NEAR_BUY = 0.03   # also buy when BUY's score is this close to the model's top choice (Q1-Q4 only)

# RL settings
STATE_DIM = 18             # number of features fed to the DQN
ACTION_DIM = 3             # 0=HOLD, 1=BUY, 2=SELL
REPLAY_BUFFER_SIZE = 10_000
BATCH_SIZE = 64
GAMMA = 0.95               # discount factor
LR = 1e-3
EPSILON_START = 1.0        # 100% random at first
EPSILON_END = 0.10         # settle at 10% exploration
EPSILON_DECAY = 0.995      # decay per episode
TARGET_UPDATE_FREQ = 50    # sync target network every N steps
RETRAIN_EPISODES = 200     # episodes per daily retrain

MODEL_DIR = os.path.join(STATE_DIR, "rl_checkpoints")
WATCHLIST_FILE = os.path.join(STATE_DIR, "penny_watchlist.json")


# Dec 9: new penny buys paused. Every setting tried has lost (all time about -$710; Dec 7-8 the
# pullback group went 0 for 9). Open penny trades still exit normally; the scan, retraining and
# exit handling keep running, so this can be switched back on by setting it to False.
PAUSED = True
