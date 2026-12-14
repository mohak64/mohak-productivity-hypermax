"""Learned shortcuts: Jadoo gets faster the more it is used (idea credited to Atticus, MIT).

- Automatic: when Claude (tier 1) plans a command and every step succeeds, the plan is stored
  under the normalised command. Saying it again (or nearly the same words) replays the plan with
  no AI. Plans that depend on context ("this", "it", "the same", what's on screen) or carry
  message text are never learned, because replaying them would be wrong next time.
- Named: "when I say focus mode, close Slack and open Paradev" stores the plan for the second
  part under the name. "forget focus mode" removes it.

Stored in ~/.jadoo/learned.json (private). Replayed plans still pass the confirmation check.
"""

from __future__ import annotations

import difflib
import json
import re
import time
from pathlib import Path

FILE = Path.home() / ".jadoo" / "learned.json"

# Words that make a command depend on the moment (screen, last action): never auto-learn these.
CONTEXTUAL = re.compile(r"\b(this|that|these|those|it|its|here|there|same|again|previous|back|last|"
                        r"current|selected|above|below|first|second|third|next one|him|her|them)\b", re.I)
# Actions whose arguments are one-off content.
# press_keys: what a key does depends on what is focused at that moment (a misheard "Sachin" once
# became "press Enter in Chrome" and was learned).
# Complaints, corrections and chat ("I can't see chrome", "permission granted", "no, not that")
# replan fine once but are not commands to replay forever.
NOT_A_COMMAND = re.compile(r"\b(i|i'm|i am|my|me|can't|cannot|still|not|no|didn't|doesn't|try again|why|"
                           r"permission|granted|perfect|thanks|thank you|ok|okay)\b", re.I)
NOT_LEARNABLE = {"say", "type_text", "slack_message", "agent_task", "start_typing", "press_keys"}
FUZZY = 0.92

TEACH = re.compile(r"(?:when(?:ever)?|if)\s+i\s+say\s+[\"']?(.+?)[\"']?\s*(?:,|then|you should|please|jadoo)\s*"
                   r"(?:then\s+|you should\s+|please\s+)?(.+)", re.I)
# "forget X" or "delete/remove the shortcut X" — never a bare "delete …" ("delete last line" is an edit)
FORGET = re.compile(r"(?:forget\s+(?:the\s+)?(?:shortcut\s+)?|(?:delete|remove)\s+(?:the\s+)?shortcut\s+)[\"']?(.+?)[\"']?(?:\s+shortcut)?", re.I)
LIST = re.compile(r"(?:what|which|list)\b.*\b(?:shortcuts?|commands?)\b.*|(?:list|show)\s+(?:my\s+)?shortcuts?", re.I)


def normalise(text: str) -> str:
    t = re.sub(r"[^a-z0-9 ]", " ", text.lower())
    t = re.sub(r"\b(please|can you|could you|just|now|jadoo|hey)\b", " ", t)
    return " ".join(t.split())


def _load() -> dict:
    try:
        return json.loads(FILE.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def _save(d: dict) -> None:
    FILE.parent.mkdir(exist_ok=True)
    FILE.write_text(json.dumps(d, indent=1))


def lookup(command: str) -> tuple[str, list[dict]] | None:
    """(key, actions) for a known command, exact first, then nearly-identical wording."""
    d, key = _load(), normalise(command)
    if not key:
        return None
    keys = [k for k in d if k != "_forgotten"]
    hit = key if key in keys else next(iter(difflib.get_close_matches(key, keys, n=1, cutoff=FUZZY)), None)
    if not hit:
        return None
    d[hit]["uses"] = d[hit].get("uses", 0) + 1
    d[hit]["last"] = time.time()
    _save(d)
    return hit, d[hit]["actions"]


def learnable(command: str, actions: list[dict]) -> bool:
    # a single word is too likely a mishearing to become a permanent shortcut (names taught with
    # "when I say …" are fine: that path uses remember(named=True) directly)
    return (bool(actions) and len(normalise(command).split()) >= 2 and not CONTEXTUAL.search(command)
            and not NOT_A_COMMAND.search(command)
            and normalise(command) not in _load().get("_forgotten", {}).get("actions", [])
            and all(a.get("action") not in NOT_LEARNABLE for a in actions))


def remember(command: str, actions: list[dict], named: bool = False) -> str:
    d, key = _load(), normalise(command)
    if named and key in d.get("_forgotten", {}).get("actions", []):
        d["_forgotten"]["actions"].remove(key)  # taught again on purpose
    d[key] = {"actions": actions, "named": named, "uses": 0, "created": time.time(), "said": command}
    _save(d)
    return key


def forget(name: str) -> bool:
    d, key = _load(), normalise(name)
    hit = key if key in d else next(iter(difflib.get_close_matches(key, [k for k in d if k != "_forgotten"], n=1, cutoff=0.8)), None)
    if not hit or hit == "_forgotten":
        return False
    del d[hit]
    # remember that it was forgotten, so it isn't auto-learned again from a lucky re-plan
    d.setdefault("_forgotten", {"actions": [], "named": False}).setdefault("actions", []).append(hit)
    _save(d)
    return True


def listing() -> str:
    d = _load()
    named = [k for k, v in d.items() if v.get("named") and k != "_forgotten"]
    auto = [k for k, v in d.items() if not v.get("named") and k != "_forgotten"]
    return f"named: {', '.join(named) or 'none'}; learned automatically: {len(auto)}"
