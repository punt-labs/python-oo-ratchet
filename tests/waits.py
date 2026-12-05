"""The two unattended waits behind ``make wait-quiet`` and ``make pr-wait``.

Each ends: on success, on a broken check (non-zero, with the error) or at its
time limit. A wait that can run for ever is a session that never reports back.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

_NOT_YET = "no checks reported"


def quiet(limit: float, minutes: float, poll: float) -> int:
    """Wait until the 5-minute load average is under ``limit``."""
    end = time.monotonic() + minutes * 60
    while True:
        load = os.getloadavg()[1]
        sys.stdout.write(f"load {load:.1f}, waiting for under {limit:g}\n")
        sys.stdout.flush()
        if load < limit:
            return 0
        if time.monotonic() >= end:
            sys.stderr.write(f"load still at or over {limit:g} after {minutes:g} min\n")
            return 1
        time.sleep(poll)


def checks(number: int, minutes: float, poll: float) -> int:
    """Wait for a pull request's checks and return ``gh``'s verdict.

    Right after a push no check is registered yet; that answer is asked again.
    """
    command = ["gh", "pr", "checks", str(number), "--watch", "--interval", "30"]
    end = time.monotonic() + minutes * 60
    while (left := end - time.monotonic()) > 0:
        try:
            run = subprocess.run(
                command, capture_output=True, text=True, check=False, timeout=left
            )
        except subprocess.TimeoutExpired:
            break
        if _NOT_YET not in run.stderr:
            sys.stdout.write(run.stdout)
            sys.stderr.write(run.stderr)
            return run.returncode
        time.sleep(poll)
    sys.stderr.write(f"gave up on pull request {number} after {minutes:g} min\n")
    return 1


def main(argv: list[str] | None = None) -> int:
    """Parse ``quiet LIMIT`` or ``checks NUMBER`` and wait."""
    parser = argparse.ArgumentParser(prog="waits")
    verbs = parser.add_subparsers(dest="verb", required=True)
    load = verbs.add_parser("quiet")
    load.add_argument("limit", type=float)
    load.add_argument("--minutes", type=float, default=240)
    load.add_argument("--poll", type=float, default=60)
    pull = verbs.add_parser("checks")
    pull.add_argument("number", type=int)
    pull.add_argument("--minutes", type=float, default=30)
    pull.add_argument("--poll", type=float, default=15)
    args = parser.parse_args(argv)
    if args.verb == "quiet":
        return quiet(args.limit, args.minutes, args.poll)
    return checks(args.number, args.minutes, args.poll)


if __name__ == "__main__":
    sys.exit(main())
