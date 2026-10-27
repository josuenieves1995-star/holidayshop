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

# Models, logs, journal and learning state live here (cached between cloud runs).
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_DIR = os.getenv("TRADING_STATE_DIR", os.path.join(BASE_DIR, "state"))
os.makedirs(STATE_DIR, exist_ok=True)

# ---------------------------------------------------------------------------
# Budget: the bots act as if this is all the money they have.
# Their cash and holdings are rebuilt from their own Alpaca orders every run
# (tagged with ORDER_PREFIX), so other positions in the account are ignored.
# ---------------------------------------------------------------------------
TRADE_SIZE = 100.0              # dollars per trade
MAX_TOTAL_POSITIONS = 30        # main + penny combined
BUDGET = TRADE_SIZE * MAX_TOTAL_POSITIONS  # $3,000 pool so 30 trades can be open at once
MIN_ORDER = 1.0                 # Alpaca's minimum fractional order
ORDER_PREFIX = "tb"             # client_order_id prefix for bot orders
LEDGER_START = "2026-10-26T00:00:00Z"  # ignore orders before the budget started
PAUSE_BELOW_EQUITY = BUDGET * 0.6  # stop buying if the pool has lost 40%

# Small-account rule (pattern day trader): max 3 same-day round trips per 5 trading days.
MAX_DAY_TRADES = 3

# Stocks the main agent trades. The penny agent never touches these.
# 30 liquid large caps/ETFs: more signals to trade and more history to learn from.
WATCHLIST = [
    "SPY", "QQQ", "IWM", "DIA", "AAPL", "MSFT", "NVDA", "AMD", "META", "AMZN",
    "TSLA", "GOOGL", "NFLX", "AVGO", "CRM", "ORCL", "ADBE", "INTC", "QCOM", "MU",
    "JPM", "BAC", "WFC", "GS", "V", "MA", "XOM", "CVX", "UNH", "LLY",
]

# Main agent
# Tighter exits and shorter holds finish trades faster -> more results to learn from.
MAIN_MAX_POSITIONS = 15
STOP_LOSS_PCT = 0.02            # exit at -2%
TAKE_PROFIT_PCT = 0.03          # exit at +3%
MAX_HOLD_DAYS = 3               # exit after 3 trading days to recycle cash
MIN_SIGNAL_CONFIDENCE = 0.52    # starting bar; the bot adjusts it from its own results
CONFIDENCE_BOUNDS = (0.50, 0.70)
REQUIRE_MODEL_EDGE = False      # learning mode: trade even if backtests don't show an edge
RETRAIN_INTERVAL_DAYS = 7
LOOKBACK_DAYS = 730             # 2 years of daily bars for training
NO_NEW_ENTRIES_BEFORE_CLOSE_MIN = 15
