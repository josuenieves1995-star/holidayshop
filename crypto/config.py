import os
from dotenv import load_dotenv

load_dotenv()

ALPACA_API_KEY = os.getenv("ALPACA_API_KEY", "").strip()
ALPACA_SECRET_KEY = os.getenv("ALPACA_SECRET_KEY", "").strip()
ALPACA_MODE = os.getenv("ALPACA_MODE", "paper").strip().lower()

if not ALPACA_API_KEY or not ALPACA_SECRET_KEY:
    raise SystemExit("Missing Alpaca keys. Set ALPACA_API_KEY and ALPACA_SECRET_KEY.")
if ALPACA_MODE not in ("paper", "live"):
    raise SystemExit(f"ALPACA_MODE must be 'paper' or 'live', got '{ALPACA_MODE}'.")
# Live trading needs a second, deliberate switch so one typo can't spend real money.
if ALPACA_MODE == "live" and os.getenv("ALLOW_LIVE_TRADING", "") != "yes":
    raise SystemExit("ALPACA_MODE=live but ALLOW_LIVE_TRADING is not 'yes'. Refusing to trade real money.")
PAPER = ALPACA_MODE == "paper"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_DIR = os.getenv("CRYPTO_STATE_DIR", os.path.join(BASE_DIR, "state"))
os.makedirs(STATE_DIR, exist_ok=True)

# ---------------------------------------------------------------------------
# Separate $100 accounts (C01-C72; C31-C72 added Dec 2), same idea as the stock bot. Each account makes
# one trade at a time with all its money, never more than $100 per trade until it
# reaches $1,000 (then 25% of its balance). Balances are rebuilt every run from the
# crypto bot's own tagged Alpaca orders ("cb-..."), so stock-bot orders are ignored.
# ---------------------------------------------------------------------------
NUM_ACCOUNTS = 72   # C73-C84 (crypto news, Dec 14-19) removed: news trading is stocks only
ACCOUNT_START = 100.0
BUDGET = NUM_ACCOUNTS * ACCOUNT_START
MAX_TRADE = 100.0
SCALE_UP_AT = 1000.0
SCALED_TRADE_PCT = 0.25
MIN_ORDER = 1.0
ORDER_PREFIX = "cb"
LEDGER_START = "2026-11-07T09:09:00Z"  # fresh start for the scalping groups
# Accounts restarted at $100 because their books were damaged (orders before the time are ignored).
ACCOUNT_RESETS = {
    "C08": "2026-11-11T16:05:00Z",   # ~$48 lost from its books by the Nov 9-10 order-history bug
    "C26": "2026-11-13T23:05:00Z",   # books showed an XRP position that wasn't in the Alpaca account
    "C39": "2026-12-22T21:15:00Z",   # Dec 22: restarted at $100 after the buy/sell loop on freed holdings (PR #72)
    "C47": "2026-12-22T21:15:00Z",   # Dec 22: restarted at $100 after the buy/sell loop on freed holdings (PR #72)
    "C48": "2026-12-22T21:15:00Z",   # Dec 22: restarted at $100 after the buy/sell loop on freed holdings (PR #72)
    "C59": "2026-12-22T21:15:00Z",   # Dec 22: restarted at $100 after the buy/sell loop on freed holdings (PR #72)
    "C60": "2026-12-22T21:15:00Z",   # Dec 22: restarted at $100 after the buy/sell loop on freed holdings (PR #72)
}

# Trading fee assumed per buy and per sell (Alpaca's crypto taker fee for small accounts).
# Applied in the bookkeeping so results reflect what a real account would pay.
FEE = 0.0025

# Coins to trade (only those Alpaca lists as tradable are used).
# DOGE dropped Dec 2: the only losing coin after BTC/ETH left (Nov 23-26: 45% wins, -$46;
# Nov 30-Dec 1: 67% wins, the only coin below 100%). Open DOGE trades still exit normally.
# BTC and ETH dropped Nov 23: they move too little for the targets after fees and hit stops
# (Nov 13-23: BTC 47% wins / -$132, ETH 60% / -$71). UNI, AAVE, LINK dropped Nov 13; SHIB Nov 11.
# SOL dropped Dec 7: the worst coin in both the Dec 3-4 crash and the Dec 6 rebound
# (Dec 3-6: 98 trades, about -$118; Dec 6 alone 54% wins, -$26 while the rest won 85%).
# BCH dropped Dec 12: the only losing coin Dec 6-12 (207 trades, 69% wins, -$4; Dec 10 alone
# 29% wins, -$48). Open BCH trades still exit normally.
# XRP dropped Dec 30: the weakest coin again (Dec 27-29: 35 trades, 20% wins, -$74; since Dec 20
# +$8 over 153 trades while DOT, AVAX and LTC each made $50-75). Open XRP trades still exit normally.
UNIVERSE = [
    "AVAX/USD", "LTC/USD", "DOT/USD",
]


# strategies.csv only ranks trades opened on/after this date.
STRATEGY_START = "2026-11-13"
