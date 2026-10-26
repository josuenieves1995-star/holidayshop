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
TOP_N_STOCKS = 20          # trade the top N by volume each day

# Risk (tighter than the main agent - penny stocks are volatile)
MAX_POSITION_PCT = 0.05    # 5% of portfolio per trade
MAX_OPEN_POSITIONS = 2
STOP_LOSS_PCT = 0.03       # 3% stop loss
TAKE_PROFIT_PCT = 0.06     # 6% take profit (2:1)
MAX_DAILY_LOSS_PCT = 0.04  # halt new penny buys if account is down 4% since yesterday
NO_NEW_ENTRIES_BEFORE_CLOSE_MIN = 15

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
