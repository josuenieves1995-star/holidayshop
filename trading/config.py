import os
from dotenv import load_dotenv

load_dotenv()

ALPACA_API_KEY = os.getenv("ALPACA_API_KEY", "").strip()
ALPACA_SECRET_KEY = os.getenv("ALPACA_SECRET_KEY", "").strip()
ALPACA_MODE = os.getenv("ALPACA_MODE", "paper").strip().lower()

if not ALPACA_API_KEY or not ALPACA_SECRET_KEY:
    raise SystemExit(
        "Missing Alpaca keys. Set ALPACA_API_KEY and ALPACA_SECRET_KEY "
        "(in .env on a PC, or as GitHub repository secrets for the cloud bot)."
    )
if ALPACA_MODE not in ("paper", "live"):
    raise SystemExit(f"ALPACA_MODE must be 'paper' or 'live', got '{ALPACA_MODE}'.")
# Live trading needs a second, deliberate switch so one typo can't spend real money.
if ALPACA_MODE == "live" and os.getenv("ALLOW_LIVE_TRADING", "") != "yes":
    raise SystemExit("ALPACA_MODE=live but ALLOW_LIVE_TRADING is not 'yes'. Refusing to trade real money.")

PAPER = ALPACA_MODE == "paper"

# Models, logs and trade history live here (cached between cloud runs).
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_DIR = os.getenv("TRADING_STATE_DIR", os.path.join(BASE_DIR, "state"))
os.makedirs(STATE_DIR, exist_ok=True)

# Stocks the main agent trades. The penny agent never touches these.
WATCHLIST = [
    "SPY", "QQQ", "AAPL", "MSFT", "NVDA",
    "AMD", "META", "AMZN", "TSLA", "GOOGL",
]

# Risk settings
MAX_POSITION_PCT = 0.10        # 10% of portfolio per trade (fractional shares)
MAX_OPEN_POSITIONS = 5         # at most 5 main-agent positions at once
STOP_LOSS_PCT = 0.03           # exit at -3%
TAKE_PROFIT_PCT = 0.06         # exit at +6% (2:1 reward/risk)
MAX_DAILY_LOSS_PCT = 0.05      # halt new trades if account is down 5% since yesterday's close
MIN_SIGNAL_CONFIDENCE = 0.60   # only buy when the model is 60%+ confident
REQUIRE_MODEL_EDGE = True      # don't buy at all if the model tests no better than guessing
RETRAIN_INTERVAL_DAYS = 7
LOOKBACK_DAYS = 730            # 2 years of daily bars for training
NO_NEW_ENTRIES_BEFORE_CLOSE_MIN = 15

# Local scheduler (PC mode). Market hours come from Alpaca's clock, so time zone doesn't matter.
CYCLE_MINUTES = 15
