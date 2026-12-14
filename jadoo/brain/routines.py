"""Routines: commands Jadoo runs by itself at set times (idea credited to Atticus, MIT).

    "every weekday at 9, open Slack and Paradev on the monitor"
    "every day at 6:30 pm, pause the music"
    "every morning at 9:15, gold research"            (can call a named shortcut)
    "what routines do I have" · "delete the 9 o'clock routine" · "delete all routines"

At the time, the brain runs the command exactly as if the owner had said "Jadoo, <command>",
so fast path, learned shortcuts, Claude and the confirmation gate all apply. A run missed
because the Mac was asleep still happens if it is at most LATE_OK late; otherwise it is skipped.
Stored in ~/.jadoo/routines.json.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

FILE = Path.home() / ".jadoo" / "routines.json"
LATE_OK = timedelta(minutes=10)

DAYS = {"day": set(range(7)), "morning": set(range(7)), "evening": set(range(7)), "night": set(range(7)),
        "weekday": set(range(5)), "weekdays": set(range(5)), "workday": set(range(5)),
        "weekend": {5, 6}, "weekends": {5, 6},
        **{d: {i} for i, d in enumerate(["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"])}}

TEACH = re.compile(
    r"(?:every|each|on)\s+(day|morning|evening|night|weekdays?|workday|weekends?|monday|tuesday|wednesday|thursday|"
    r"friday|saturday|sunday)s?\s+(?:at\s+)?(\d{1,2})(?:[:. ](\d{2}))?\s*(a\.?m\.?|p\.?m\.?|o'?clock)?\s*[,:]?\s+"
    r"(?:please\s+|jadoo\s+)?(.+)", re.I)
LIST = re.compile(r"(?:what|which|list|show)\b.*\broutines?\b.*", re.I)
DELETE = re.compile(r"(?:delete|remove|cancel|stop)\s+(?:the\s+|my\s+)?(all|.+?)\s*routines?", re.I)


def _load() -> list[dict]:
    try:
        return json.loads(FILE.read_text())
    except (OSError, json.JSONDecodeError):
        return []


def _save(rows: list[dict]) -> None:
    FILE.parent.mkdir(exist_ok=True)
    FILE.write_text(json.dumps(rows, indent=1))


def parse(text: str) -> dict | None:
    m = TEACH.fullmatch(text.strip(" .!?"))
    if not m:
        return None
    when, hour, minute, ampm, command = m.groups()
    hour, minute = int(hour), int(minute or 0)
    ampm = (ampm or "").lower().replace(".", "")
    if ampm == "pm" and hour < 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0
    if not ampm and when.lower() in ("evening", "night") and hour < 12:
        hour += 12
    if hour > 23 or minute > 59:
        return None
    return {"days": sorted(DAYS[when.lower()]), "time": f"{hour:02d}:{minute:02d}", "command": command.strip(),
            "said": text.strip()}


def add(routine: dict) -> None:
    rows = [r for r in _load() if not (r["time"] == routine["time"] and r["days"] == routine["days"])]
    rows.append(dict(routine, last_run=""))
    _save(rows)


def describe(r: dict) -> str:
    days = {tuple(range(7)): "every day", tuple(range(5)): "weekdays", (5, 6): "weekends"}.get(
        tuple(r["days"]), ", ".join(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][d] for d in r["days"]))
    return f"{days} at {r['time']}: {r['command']}"


def listing() -> str:
    rows = _load()
    return "; ".join(describe(r) for r in rows) if rows else "no routines"


def delete(what: str) -> int:
    rows = _load()
    if what.strip().lower() == "all":
        _save([])
        return len(rows)
    w = what.lower()
    hm = re.search(r"(\d{1,2})(?:[:. ](\d{2}))?\s*(am|pm)?", w)
    keep = []
    for r in rows:
        hit = w in r["command"].lower()
        if hm:
            h = int(hm.group(1)) + (12 if hm.group(3) == "pm" and int(hm.group(1)) < 12 else 0)
            hit = hit or r["time"] == f"{h:02d}:{int(hm.group(2) or 0):02d}"
        if not hit:
            keep.append(r)
    _save(keep)
    return len(rows) - len(keep)


def due(now: datetime | None = None) -> list[dict]:
    """Routines whose time has come (and not run yet for this occurrence); marks them as run."""
    now = now or datetime.now()
    rows, out, changed = _load(), [], False
    for r in rows:
        h, m = map(int, r["time"].split(":"))
        occurrence = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if occurrence > now:
            occurrence -= timedelta(days=1)
        if occurrence.weekday() not in r["days"] or r.get("last_run") == occurrence.isoformat():
            continue
        if now - occurrence <= LATE_OK:
            out.append(r)
        r["last_run"] = occurrence.isoformat()  # also marks a too-late occurrence as skipped
        changed = True
    if changed:
        _save(rows)
    return out
