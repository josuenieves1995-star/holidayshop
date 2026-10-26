"""
Runs first in every trading-bot job (standard library only, so it's fast).
Decides whether the rest of the job should run:
  1. Stop if this month's estimated Actions minutes for the repo are near the cap.
  2. Skip if the stock market is closed (unless the run was started manually with force).
Writes run=true/false to $GITHUB_OUTPUT.
"""
import json
import math
import os
import urllib.request
from datetime import datetime, timezone

CAP = int(os.getenv("MAX_MONTHLY_MINUTES", "1000"))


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


def market_open() -> bool:
    data = get("https://paper-api.alpaca.markets/v2/clock", {
        "APCA-API-KEY-ID": os.environ["ALPACA_API_KEY"],
        "APCA-API-SECRET-KEY": os.environ["ALPACA_SECRET_KEY"],
    })
    return bool(data.get("is_open"))


def main():
    run, why = True, ""
    used = minutes_used_this_month()
    if used >= CAP:
        run, why = False, f"Monthly safety cap reached ({used}/{CAP} min) - bot paused until next month."
    elif os.getenv("FORCE") == "true":
        why = "Manual run (forced)."
    elif not market_open():
        run, why = False, "Market closed - nothing to do."
    else:
        why = "Market open."

    msg = f"{why} Actions minutes this month: ~{used} of {CAP} cap (GitHub free tier: 2,000)."
    print(msg)
    with open(os.environ["GITHUB_OUTPUT"], "a") as f:
        f.write(f"run={'true' if run else 'false'}\n")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
        f.write(msg + "\n")


if __name__ == "__main__":
    main()
