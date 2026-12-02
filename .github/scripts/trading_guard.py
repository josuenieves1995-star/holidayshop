"""
Runs first in every trading-bot job (standard library only, so it's fast).
Decides whether the rest of the job should run:
  1. Stop if this month's estimated Actions minutes for the repo are near the cap. A public
     repo has free, unlimited minutes: no cap, and the job keeps trading for LOOP_MINUTES
     (writes until=<epoch> for repeat.py; until=0 = one cycle).
  2. mode=trade while the market is open (always, with ALWAYS_OPEN=true for crypto),
     mode=prep in the ~2 hours before it opens (morning scan, retrain and briefing),
     otherwise skip.
Writes mode=trade|prep|skip and run=true|false to $GITHUB_OUTPUT.
"""
import json
import math
import os
import re
import time
import urllib.request
from datetime import datetime, timezone

CAP = int(os.getenv("MAX_MONTHLY_MINUTES", "1000"))
PREP_WINDOW_MIN = 120  # a run this close before the open does the morning prep


def get(url: str, headers: dict) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as r:
        return json.loads(r.read())


def minutes_used_this_month() -> int:
    """Upper-bound estimate: every run in the repo this month, each rounded up to whole minutes
    (GitHub bills each job rounded up to the minute)."""
    repo, token = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"]
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    month = datetime.now(timezone.utc).strftime("%Y-%m-01")
    total, page = 0, 1
    while True:
        data = get(f"https://api.github.com/repos/{repo}/actions/runs"
                   f"?created=%3E%3D{month}&per_page=100&page={page}", headers)
        runs = data.get("workflow_runs", [])
        for run in runs:
            if not run.get("run_started_at") or run.get("status") != "completed":
                continue
            start = datetime.fromisoformat(run["run_started_at"].replace("Z", "+00:00"))
            end = datetime.fromisoformat(run["updated_at"].replace("Z", "+00:00"))
            total += max(1, math.ceil((end - start).total_seconds() / 60))
        if len(runs) < 100:
            return total
        page += 1


def repo_is_public() -> bool:
    repo, token = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"]
    try:
        return get(f"https://api.github.com/repos/{repo}", {
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}).get("private") is False
    except Exception as e:  # unsure = treat as private (keep the cap)
        print(f"(couldn't read repo visibility: {e})")
        return False


def market_mode() -> str:
    if os.getenv("ALWAYS_OPEN") == "true":  # crypto trades 24/7: no clock check needed
        return "trade"
    data = get("https://paper-api.alpaca.markets/v2/clock", {
        "APCA-API-KEY-ID": os.environ["ALPACA_API_KEY"],
        "APCA-API-SECRET-KEY": os.environ["ALPACA_SECRET_KEY"],
    })
    if data.get("is_open"):
        return "trade"
    if os.getenv("PREP_RUN") != "true":  # only the dedicated morning schedule does prep
        return "skip"
    now, next_open = _parse(data["timestamp"]), _parse(data["next_open"])
    return "prep" if (next_open - now).total_seconds() <= PREP_WINDOW_MIN * 60 else "skip"


def _parse(ts: str) -> datetime:
    """Alpaca timestamps can carry nanoseconds; trim to microseconds for Python."""
    ts = ts.replace("Z", "+00:00")
    m = re.match(r"(.*T\d\d:\d\d:\d\d)(\.\d+)?(.*)", ts)
    frac = (m.group(2) or "")[:7]
    return datetime.fromisoformat(m.group(1) + frac + m.group(3))


def main():
    public = repo_is_public()
    used = minutes_used_this_month()
    if not public and used >= CAP:
        mode, why = "skip", f"Monthly safety cap reached ({used}/{CAP} min) - bot paused until next month."
    else:
        mode = market_mode()
        if os.getenv("FORCE_PREP") == "true":
            mode = "prep"
        elif mode == "skip" and os.getenv("FORCE") == "true":
            mode = "trade"
        why = {"trade": "Market open - trading.", "prep": "Before the open - morning prep.",
               "skip": "Market closed - nothing to do."}[mode]

    loop = int(os.getenv("LOOP_MINUTES", "0")) if public else 0
    until = int(time.time()) + loop * 60 if loop else 0
    if public:
        msg = (f"{why} Public repo: Actions minutes are free (~{used} used this month), "
               + (f"trading for {loop} minutes." if loop else "one cycle."))
    else:
        msg = f"{why} Actions minutes this month: ~{used} of {CAP} cap (GitHub free tier: 2,000)."
    print(msg)
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write(f"mode={mode}\nrun={'false' if mode == 'skip' else 'true'}\nuntil={until}\n")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
        f.write(msg + "\n")


if __name__ == "__main__":
    main()
