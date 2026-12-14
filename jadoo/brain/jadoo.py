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


def asr(argv: list[str]) -> int:
    """jadoo asr record       read the private test sentences aloud (resumes where you stopped)
       jadoo asr record s13 s20-s29   re-record only these
       jadoo asr redo-all     record every sentence again
       jadoo asr status | stop
    While recording, the sentence to read is shown here and on the island; say "redo" to read the
    previous one again, "skip" to skip one, "stop recording" to stop. Nothing you read is executed."""
    action = {"record": "start", "redo-all": "redo_all"}.get(argv[0] if argv else "status", argv[0] if argv else "status")
    ids = []
    for a in argv[1:]:  # "s20-s29" ranges
        m = __import__("re").fullmatch(r"s?(\d+)(?:-s?(\d+))?", a)
        if m:
            ids += [f"s{n:02d}" for n in range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1)]

    def call(a: str) -> dict:
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/asr", method="POST",
                                     data=json.dumps({"action": a, "ids": ids or None}).encode(),
                                     headers={"Content-Type": "application/json", "X-Jadoo-Token": token()})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    try:
        st = call(action)
        if action not in ("start", "redo_all") or st.get("mode") != "asr":
            print(json.dumps(st, indent=2))
            return 0
        print("Recording. Read each sentence naturally, then pause. Say 'redo', 'skip' or 'stop recording'.\n")
        shown = None
        while st.get("mode") == "asr":
            if st.get("text") != shown:
                shown = st.get("text")
                print(f"  [{st['n']:>2}/{st['total']}] {st.get('id') or ''}  {shown}", flush=True)
            time.sleep(0.4)
            st = call("status")
        print(f"\nDone: {st.get('recorded', 0)} recordings in ~/.jadoo/asr/corpus")
        return 0
    except OSError as e:
        print(f"jadoo: brain service not reachable ({e})", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        call("stop")
        print("\nstopped")
        return 0


def main() -> int:
    if sys.argv[1:2] == ["enroll"]:
        return enroll(sys.argv[2:])
    if sys.argv[1:2] == ["asr"]:
        return asr(sys.argv[2:])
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
