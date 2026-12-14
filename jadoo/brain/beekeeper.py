"""Beekeeper Studio: connect to a saved connection by (misheard) spoken name.

The names come from Beekeeper's own local database (read-only), so nothing private is kept
in this repo and new connections work without teaching Jadoo anything."""
from __future__ import annotations

import difflib
import json
import re
import sqlite3
from pathlib import Path

APP_DB = Path.home() / "Library" / "Application Support" / "beekeeper-studio" / "app.db"
# How speech recognition mangles the words these names are made of.
SOUNDS_LIKE = {"pro": "prod", "broad": "prod", "product": "prod", "production": "prod", "prot": "prod",
               "goal": "gold", "gol": "gold", "golden": "gold", "my sequel": "mysql", "my sql": "mysql",
               "sequel": "mysql", "staging": "stage"}


PRIVATE = Path.home() / ".jadoo" / "beekeeper.json"  # {"sounds_like": {"misheard": "word"}}: names stay out of the repo


def _sounds_like() -> dict:
    try:
        return {**SOUNDS_LIKE, **json.loads(PRIVATE.read_text()).get("sounds_like", {})}
    except (OSError, ValueError):
        return SOUNDS_LIKE


def saved_names() -> list[str]:
    try:
        with sqlite3.connect(f"file:{APP_DB}?mode=ro", uri=True, timeout=1) as db:
            return [r[0] for r in db.execute("select name from saved_connection") if r[0]]
    except sqlite3.Error:
        return []


def _norm(s: str) -> str:
    s = re.sub(r"[^a-z0-9 ]", " ", s.lower())
    for k, v in _sounds_like().items():
        s = re.sub(rf"\b{re.escape(k)}\b", v, s)
    return " ".join(s.split())


def match(spoken: str, names: list[str] | None = None) -> str | None:
    """The saved connection the owner meant, or None when nothing is clearly closest."""
    names = saved_names() if names is None else names
    said = _norm(spoken)
    if not said or not names:
        return None

    holders = [n for n in names if set(said.split()) <= set(_norm(n).split())]
    if len(holders) == 1:  # every word said is in exactly one name ("vendor"): that's it
        return holders[0]

    def score(n: str) -> float:
        nn = _norm(n)
        ratio = difflib.SequenceMatcher(None, said, nn).ratio()
        sw, nw = set(said.split()), set(nn.split())
        overlap = len(sw & nw) / len(nw | sw)
        return 0.6 * ratio + 0.4 * overlap

    ranked = sorted(((score(n), n) for n in names), reverse=True)
    best, name = ranked[0]
    runner = ranked[1][0] if len(ranked) > 1 else 0
    return name if best >= 0.55 and best - runner >= 0.05 else None
