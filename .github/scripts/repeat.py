"""
Run bot commands again and again until a deadline (public repo: Actions minutes are free).

    python3 repeat.py UNTIL_EPOCH EVERY_SECONDS "command 1" ["command 2" ...]

UNTIL_EPOCH 0 = run once (private repo: minutes are capped). Each cycle runs the commands in
order and starts EVERY_SECONDS after the previous one started (right away if that one ran
longer). No cycle starts within a minute of the deadline. Exits 1 if any command failed.
"""
import subprocess
import sys
import time

END_MARGIN = 60   # seconds kept free before the deadline for the spreadsheet/state steps


def main():
    until, every, cmds = float(sys.argv[1]), float(sys.argv[2]), sys.argv[3:]
    failed, n = False, 0
    while True:
        start = time.time()
        n += 1
        for cmd in cmds:
            failed |= subprocess.run(cmd, shell=True).returncode != 0
        nxt = start + every
        if not until or nxt + END_MARGIN > until:
            break
        time.sleep(max(0.0, nxt - time.time()))
    print(f"{n} cycle(s) run{' - at least one command failed' if failed else ''}.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
