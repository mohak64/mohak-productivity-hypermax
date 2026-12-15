"""Task tracker: every long-running thing Jadoo does gets a numbered task the owner can see and ask about.

Kinds: "agent" (screen agent; one at a time, the rest queue), "gold_cx" (background triage),
"cx_session" (a Claude session in Cursor drafting one CX reply). States: queued, running,
needs_confirm, done, failed, cancelled. Kept in ~/.jadoo/tasks.json (last 30). Shown in the floating
bar and answered by "Jadoo, what are my tasks", cancelled by "Jadoo, cancel task 3".
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

FILE = Path.home() / ".jadoo" / "tasks.json"
ACTIVE = ("queued", "running", "needs_confirm")


class Tasks:
    def __init__(self):
        self.lock = threading.Lock()
        try:
            self.items = json.loads(FILE.read_text())
        except (OSError, json.JSONDecodeError):
            self.items = []
        for t in self.items:  # nothing survives a restart as "running"
            if t["state"] in ACTIVE and t["kind"] == "agent":
                t.update(state="cancelled", result="Jadoo restarted", ended=time.time())

    def _save(self) -> None:
        self.items = self.items[-30:]
        FILE.write_text(json.dumps(self.items, indent=1))

    def add(self, kind: str, text: str, state: str = "running", **extra) -> int:
        with self.lock:
            tid = (self.items[-1]["id"] + 1) if self.items else 1
            self.items.append({"id": tid, "kind": kind, "text": text[:140], "state": state,
                               "started": time.time(), "ended": None, "result": "", **extra})
            self._save()
            return tid

    def update(self, tid: int, state: str, result: str = "") -> None:
        with self.lock:
            for t in self.items:
                if t["id"] == tid:
                    t["state"] = state
                    if result:
                        t["result"] = result[:160]
                    if state not in ACTIVE:
                        t["ended"] = time.time()
                    elif state == "running":
                        t["started"] = time.time()
            self._save()

    def dismiss(self) -> int:
        """"clear tasks": everything off the island except a screen-agent task that is really working.
        Claude sessions in Cursor keep running there; only their rows go."""
        n, now = 0, time.time()
        with self.lock:
            for t in self.items:
                if t["state"] in ACTIVE and not (t["kind"] == "agent" and t["state"] == "running"):
                    t.update(state="done" if t["kind"] != "agent" else "cancelled", result="dismissed", ended=now - 3600)
                    n += 1
                elif t["ended"] and now - t["ended"] < 3600:
                    t["ended"] = now - 3600  # finished rows: out of the 90 s "recently done" window
                    n += 1
            self._save()
        return n

    def get(self, tid: int) -> dict | None:
        return next((t for t in self.items if t["id"] == tid), None)

    def active(self, kind: str | None = None) -> list[dict]:
        return [t for t in self.items if t["state"] in ACTIVE and (kind is None or t["kind"] == kind)]

    def visible(self, recent_seconds: float = 90) -> list[dict]:
        """For the floating bar: everything active, plus what finished in the last 90 s."""
        now = time.time()
        rows = [t for t in self.items if t["state"] in ACTIVE or (t["ended"] and now - t["ended"] < recent_seconds)]
        return [{"id": t["id"], "state": t["state"], "text": t["text"], "result": t["result"],
                 "secs": int((t["ended"] or now) - t["started"])} for t in rows[-5:]]

    def summary(self) -> str:
        """Spoken answer to "what are my tasks"."""
        now = time.time()
        act = self.active()
        done = [t for t in self.items if t["state"] in ("done", "failed") and t["ended"] and now - t["ended"] < 3600]
        if not act and not done:
            return "No tasks right now"
        parts = []
        for t in act:
            label = {"queued": "waiting", "running": "running", "needs_confirm": "needs your OK"}[t["state"]]
            parts.append(f"task {t['id']} {label}: {t['text'][:60]}")
        if done:
            last = done[-1]
            parts.append(f"{len(done)} finished in the last hour; last: {last['text'][:50]}, "
                         f"{'done' if last['state'] == 'done' else 'failed'}"
                         + (f", {last['result'][:60]}" if last["result"] else ""))
        return ". ".join(parts)
