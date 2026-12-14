"""Facts the owner teaches Jadoo by voice ("Jadoo, remember the wealth stage pipeline is <url>").

Stored as lines in ~/.jadoo/knowledge.md (private, editable by hand) and given to Claude with every
command it plans and every screen-agent task, so "open the wealth stage pipeline" just works later.
"""

from __future__ import annotations

import re
import time
from pathlib import Path

FILE = Path.home() / ".jadoo" / "knowledge.md"
REMEMBER = re.compile(r"(?:please )?(?:remember|note|save|keep in mind)(?: that)?[,:]?\s+(.+)", re.I)
FORGET = re.compile(r"(?:please )?forget (?:that |about )?(.+)", re.I)
RECALL = re.compile(r"what do you (?:know|remember)(?: about me)?|what have you remembered", re.I)


def facts() -> list[str]:
    try:
        return [l[2:].strip() for l in FILE.read_text().splitlines() if l.startswith("- ")]
    except OSError:
        return []


def remember(fact: str) -> None:
    FILE.parent.mkdir(exist_ok=True)
    if not FILE.exists():
        FILE.write_text("# What the owner told Jadoo to remember\n\n")
    with FILE.open("a") as f:
        f.write(f"- {fact.strip().rstrip('.')} ({time.strftime('%d %b %Y')})\n")


def forget(words: str) -> int:
    """Drop facts that contain the given words; returns how many."""
    stop = {"the", "a", "an", "my", "that", "about", "this", "fact", "thing", "of", "is", "to"}
    wanted = [w for w in re.findall(r"[a-z0-9]+", words.lower()) if w not in stop]
    keep, gone = [], 0
    for fact in facts():
        if wanted and all(w in fact.lower() for w in wanted):
            gone += 1
        else:
            keep.append(fact)
    FILE.write_text("# What the owner told Jadoo to remember\n\n" + "".join(f"- {k}\n" for k in keep))
    return gone


def for_prompt() -> str:
    f = facts()
    return "\n".join(f"- {x}" for x in f[-40:]) if f else ""
