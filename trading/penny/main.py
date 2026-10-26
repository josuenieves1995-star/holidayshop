"""
Penny stock RL trading agent. Runs alongside the main agent on the same account.

Usage (from the trading folder):
    python -m penny.main           # run on a loop (PC mode)
    python -m penny.main prep      # scan + retrain for the day (morning, cloud bot)
    python -m penny.main once      # prepare the day if needed, then one cycle (cloud bot)
    python -m penny.main train     # scan + retrain the RL model now
    python -m penny.main scan      # just scan and print penny stocks
    python -m penny.main status    # print RL agent status
"""
import json
import os
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from penny.config import WATCHLIST_FILE
from penny.rl_model import DQNAgent
from penny.scanner import scan_penny_stocks
from penny.trainer import daily_retrain
from penny.trader import run_cycle
from penny.logger import log_event

CYCLE_MINUTES = 30


def _today() -> str:
    return datetime.now(ZoneInfo("America/New_York")).date().isoformat()


def load_watchlist() -> list[str] | None:
    """Today's watchlist if we've already prepared today, else None."""
    try:
        with open(WATCHLIST_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        return saved["symbols"] if saved.get("date") == _today() else None
    except (OSError, ValueError, KeyError):
        return None


def prepare_day(agent: DQNAgent) -> list[str]:
    """Once per trading day: scan for stocks and retrain. Cached for the rest of the day."""
    wl = load_watchlist()
    if wl is not None:
        return wl
    log_event("[Penny] Daily prep: scanning + retraining...")
    wl = scan_penny_stocks()
    if wl:
        daily_retrain(agent, wl)
        with open(WATCHLIST_FILE, "w", encoding="utf-8") as f:
            json.dump({"date": _today(), "symbols": wl}, f)
    log_event(f"[Penny] Watchlist: {wl}")
    return wl


def print_status(agent: DQNAgent):
    recent = agent.episode_rewards[-20:]
    print(f"DQN steps: {agent.steps} | epsilon: {agent.epsilon:.3f} | "
          f"avg reward (last 20 episodes): {sum(recent) / max(len(recent), 1):.2f}")
    print(f"Today's watchlist: {load_watchlist() or 'not prepared yet'}")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"

    if cmd == "scan":
        print("Top penny stocks:", scan_penny_stocks())
        return

    agent = DQNAgent()

    if cmd == "train":
        if os.path.exists(WATCHLIST_FILE):
            os.remove(WATCHLIST_FILE)
        prepare_day(agent)
    elif cmd == "prep":
        prepare_day(agent)  # morning: scan + retrain once for the day
    elif cmd == "once":
        wl = prepare_day(agent)
        if wl:
            run_cycle(agent, wl)
    elif cmd == "status":
        print_status(agent)
    elif cmd == "run":
        log_event(f"[Penny] Agent starting. Cycle every {CYCLE_MINUTES} min.")
        while True:
            try:
                wl = prepare_day(agent)
                if wl:
                    run_cycle(agent, wl)
            except Exception as e:
                log_event(f"[Penny] Cycle error: {e}")
            time.sleep(CYCLE_MINUTES * 60)
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
