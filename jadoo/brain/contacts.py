"""People and channels Jadoo can message, from ~/.jadoo/contacts.json (private; never committed).

Format (see contacts.example.json in the repo):
    {"slack_team": "T…", "contacts": [{"name": "…", "slack": "U…|C…", "channel": false, "say": ["…"]}]}
"say" lists how the name sounds / gets transcribed; matching is fuzzy on top of that.
"""

from __future__ import annotations

import difflib
import json
from pathlib import Path

FILE = Path.home() / ".jadoo" / "contacts.json"


def load() -> dict:
    try:
        return json.loads(FILE.read_text())
    except (OSError, json.JSONDecodeError):
        return {"slack_team": "", "contacts": []}


def find(spoken: str, fuzzy: bool = True) -> dict | None:
    """Best contact for a spoken name, or None if nothing is close enough."""
    s = " ".join(spoken.lower().replace("#", " ").replace("channel", " ").split())
    if not s:
        return None
    contacts = load()["contacts"]
    table = {}
    for c in contacts:
        for alias in c.get("say", []) + [c["name"].lower().lstrip("#").replace("-", " ").replace("_", " ")]:
            table[alias.lower()] = c
    if s in table:
        return table[s]
    if not fuzzy:
        return None
    match = difflib.get_close_matches(s, list(table), n=1, cutoff=0.78)
    return table[match[0]] if match else None


def names_for_prompt() -> str:
    """What Claude may address, without exposing IDs."""
    out = []
    for c in load()["contacts"]:
        out.append(f'{c["name"]} (said as: {", ".join(c.get("say", [])[:3])})')
    return "; ".join(out)
