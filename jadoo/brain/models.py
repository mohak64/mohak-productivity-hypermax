"""Which Claude model each Jadoo job uses: the smallest that does the job well (owner's rule,
16 Dec: Opus is overkill for an assistant's everyday work).

    planner     Haiku   every command the fast path / shortcuts don't cover (speed matters most);
                        a refusal from Haiku is re-planned once with `planner_hard`
    planner_hard Sonnet the second opinion above
    polish      Haiku   "fix the grammar"
    agent       Sonnet  the screen agent (multi-step clicking)
    triage      Sonnet  Gold CX / PagerDuty background checks (which items need the owner)
    session     Sonnet  Claude sessions opened in Cursor (CX / PagerDuty / Activity investigations)
    standup     Sonnet  the daily standup to the owner's own DM

Override any of them in ~/.jadoo/models.json, e.g. {"session": "opus"}, or with JADOO_MODEL_<JOB>.
Values are Claude Code model aliases ("haiku", "sonnet", "opus") or full model ids.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULTS = {"planner": "haiku", "planner_hard": "sonnet", "polish": "haiku", "agent": "sonnet",
            "triage": "sonnet", "session": "sonnet", "standup": "sonnet"}
OVERRIDES = Path.home() / ".jadoo" / "models.json"


def claude_bin() -> str:
    """The real Claude Code CLI. On a terminal's PATH `claude` can be an app's wrapper (Paradev's)."""
    import shutil
    real = Path.home() / ".local" / "bin" / "claude"
    return str(real) if real.exists() else (shutil.which("claude") or "claude")


def model(job: str) -> str:
    env = os.environ.get(f"JADOO_MODEL_{job.upper()}")
    if env:
        return env
    try:
        return json.loads(OVERRIDES.read_text()).get(job) or DEFAULTS[job]
    except (OSError, ValueError):
        return DEFAULTS[job]
