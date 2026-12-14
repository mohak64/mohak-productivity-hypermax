"""Jadoo from the keyboard: send a command as if it were spoken.

    jadoo "open chrome and move it to the monitor"
    jadoo --dry-run "open paradev settings"      # show the plan only (one-shot, no service needed)

Uses the running brain service (fast, ~1.5 s); falls back to a one-shot `claude -p` (~6 s)
when the service isn't running.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request

from actions import mac_context, run_action
from planner import PlannerError, plan
from server import PORT, token


def via_service(text: str) -> dict | None:
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/utterance", method="POST",
        data=json.dumps({"text": text, "source": "text"}).encode(),
        headers={"Content-Type": "application/json", "X-Jadoo-Token": token()})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except OSError:
        return None


def enroll(argv: list[str]) -> int:
    """jadoo enroll            start recording the owner's voice (next 10 phrases)
       jadoo enroll more       add 10 more phrases to the existing voiceprint
       jadoo enroll status     show progress / calibration
       jadoo enroll cancel"""
    action = argv[0] if argv else "start"
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/enroll", method="POST",
        data=json.dumps({"action": action}).encode(),
        headers={"Content-Type": "application/json", "X-Jadoo-Token": token()})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            print(json.dumps(json.loads(r.read()), indent=2))
        return 0
    except OSError as e:
        print(f"jadoo: brain service not reachable ({e})", file=sys.stderr)
        return 2


def main() -> int:
    if sys.argv[1:2] == ["enroll"]:
        return enroll(sys.argv[2:])
    ap = argparse.ArgumentParser(prog="jadoo")
    ap.add_argument("command", nargs="+")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    command = " ".join(args.command)

    if not args.dry_run:
        t0 = time.time()
        res = via_service(command)
        if res is not None:
            for r in res.get("results", []):
                print(f"  {r}")
            if res.get("error"):
                print(f"  error: {res['error']}")
            print(f"  ({time.time() - t0:.1f}s via brain service, mode={res.get('mode')})")
            return 0 if res.get("ok") else 1

    t0 = time.time()
    try:
        actions = plan(command, mac_context())
    except PlannerError as e:
        print(f"jadoo: {e}", file=sys.stderr)
        return 2
    for a in actions:
        print(f"  {json.dumps(a)}" if args.dry_run else f"  {run_action(a)}")
    print(f"  ({time.time() - t0:.1f}s one-shot{', dry run' if args.dry_run else ''})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
