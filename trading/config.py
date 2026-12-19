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
# Separate $100 accounts. Each account starts with $100, makes one trade at a time
# and keeps its own gains/losses, so the bots get many independent $100 track records.
# Balances are rebuilt from the bots' own tagged Alpaca orders every run, so the rest
# of the paper account is ignored. See ledger.py and the spreadsheet in sheets.py.
# ---------------------------------------------------------------------------
NUM_ACCOUNTS = 96   # A01-A30 + A43-A60 regular stocks, A31-A42 penny (paused), A61-A84 news (Dec 14), A85-A96 news part 2 (Dec 21)
ACCOUNT_START = 100.0
BUDGET = NUM_ACCOUNTS * ACCOUNT_START   # $9,600 across all accounts
MAX_ACCOUNTS_PER_STOCK = 5     # main bot: at most this many accounts hold the same stock at once
MAX_TRADE = 100.0               # no trade is ever bigger than this...
SCALE_UP_AT = 1000.0            # ...until an account grows to this balance,
SCALED_TRADE_PCT = 0.25         # then a trade can use 25% of the account (never less than $100)
MIN_ORDER = 1.0                 # Alpaca's minimum fractional order; below this an account is out
ORDER_PREFIX = "tb"             # client_order_id prefix for bot orders
LEDGER_START = "2026-10-26T00:00:00Z"  # ignore orders before the bots started
# Accounts added later start empty on this date: older orders never land in them.
ACCOUNT_OPENED = {**{f"A{i:02d}": "2026-11-24T00:00:00Z" for i in range(31, 61)},
                  **{f"A{i:02d}": "2026-12-14T00:00:00Z" for i in range(61, 85)},
                  **{f"A{i:02d}": "2026-12-21T00:00:00Z" for i in range(85, 97)}}
STRATEGY_START = "2026-11-24"  # strategies.csv only ranks trades opened on/after this date

# Small-account day-trade limit (3 same-day round trips per 5 days). Off while paper trading,
# so the bots can trade as much as possible while searching for a strategy. Set to 3 to
# simulate a real account under $25k.
MAX_DAY_TRADES = None

# Stocks the main agent trades. The penny agent never touches these.
# 30 liquid large caps/ETFs: more signals to trade and more history to learn from.
WATCHLIST = [
    "SPY", "QQQ", "IWM", "DIA", "AAPL", "MSFT", "NVDA", "AMD", "META", "AMZN",
    "TSLA", "GOOGL", "NFLX", "AVGO", "CRM", "ORCL", "ADBE", "INTC", "QCOM", "MU",
    "JPM", "BAC", "WFC", "GS", "V", "MA", "XOM", "CVX", "UNH", "LLY",
    # Cheaper large companies (usually under $100 a share), so the $100 accounts can buy whole
    # shares and use Alpaca-held stops and targets.
    "F", "T", "PFE", "VZ", "KO", "CSCO", "KMI", "HPE", "CMCSA", "SOFI", "CCL", "NU",
]

# Main agent
# Exits (stop / target / hold time) are set per strategy group in strategies.py.
MIN_SIGNAL_CONFIDENCE = 0.52    # starting bar; the bot adjusts it from its own results
CONFIDENCE_BOUNDS = (0.50, 0.70)
# One-time owner reset of the main buy bar (applied once at the next morning prep, then the bot
# keeps adjusting it as usual). Dec 7: no stock trade closed in 6 trading days with the bar
# easing 70% -> 61%, so it went straight to 55%. Dec 14: back to 55% after the learning rule
# (then run after every sell) jumped it 55% -> 68% in one bad session.
THRESHOLD_RESET = ("2026-12-14", 0.55,
                   "one bad session had pushed it to 68%; the learning rule now moves it at most once a day")
REQUIRE_MODEL_EDGE = False      # learning mode: trade even if backtests don't show an edge
RETRAIN_INTERVAL_DAYS = 7
LOOKBACK_DAYS = 730             # 2 years of daily bars for training
NO_NEW_ENTRIES_BEFORE_CLOSE_MIN = 15
