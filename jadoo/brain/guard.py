"""Claude Code PreToolUse hook for Jadoo's screen agent: blocks irreversible actions until
the owner says "confirm".

Claude Code runs this before every cua-driver tool call, with the call as JSON on stdin.
Exit 0 = allow. Exit 2 = block; stderr goes back to the agent, which is told to stop and ask.
The brain writes ~/.jadoo/confirm.json when the owner confirms by voice; one risky action may then
pass (the token is used up and expires after 2 minutes).

What counts as irreversible (kept deliberately conservative):
  - clicking an element whose label looks like send/submit/delete/merge/pay/… (label is looked
    up in the agent's own earlier screen reads, from the session transcript)
  - Enter (or typed newlines) in messaging apps, where Enter sends
  - Cmd+Enter anywhere (send in Gmail, Outlook, many web forms), Cmd+Delete (move to trash)
  - the same inside run_steps batches
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home() / ".jadoo"
TOKEN = HOME / "confirm.json"
PENDING = HOME / "pending-confirm.json"

# Only the crucial, hard-to-undo things ask for "confirm" (the owner's rule, 2026-12-14): sending or
# posting a message, deleting, money, and code/infra going live. Editing, archiving, approving,
# discarding a draft etc. never ask.
RISKY_LABEL = re.compile(
    r"\b(send|send now|post|publish|submit|delete|trash|pay|purchase|buy|checkout|place order|transfer|"
    r"merge|deploy)\b", re.I)
MESSAGING_APPS = {"Slack", "WhatsApp", "Messages", "Mail", "Microsoft Teams", "Teams", "Discord",
                  "Telegram", "Signal", "Microsoft Outlook", "Outlook", "Spark"}
ENTER_KEYS = {"return", "enter", "kp_enter", "keypad_enter"}


def app_of(pid) -> str:
    try:
        path = subprocess.run(["ps", "-p", str(int(pid)), "-o", "comm="], capture_output=True, text=True).stdout
        m = re.search(r"/([^/]+)\.app/", path)
        return m.group(1) if m else Path(path.strip()).name
    except (TypeError, ValueError):
        return ""


def label_for(token: str, transcript: str) -> str | None:
    """Find the screen-read row for an element token like 's0000002a:11' (or a browser ref)."""
    if not token or not transcript:
        return None
    try:
        text = Path(transcript).read_text(errors="ignore")[-3_000_000:]
    except OSError:
        return None
    # Screen reads sit in the transcript JSON-escaped once or twice, so quotes may appear as
    # \" or \\\". Read exactly the element's role and quoted name: never past the row.
    q = r'\\*"'
    if ":" in token:
        snap, row = token.rsplit(":", 1)
        for chunk in reversed(text.split(snap)[1:]):
            m = re.search(r"\[" + re.escape(row) + r"\]\s+(\w+)(?:\s+" + q + r'([^"\\]{0,120})' + q + ")?", chunk)
            if m:
                return f"{m.group(1)} {m.group(2) or ''}".strip()
        return None
    m = None
    for m in re.finditer(q + r'([^"\\]{1,120})' + q + r"[^\[\n\"\\]{0,40}\[ref[=:]\s*" + re.escape(token) + r"\b", text):
        pass
    return m.group(1) if m else None


def keys_of(args: dict) -> list[str]:
    k = args.get("keys") or args.get("key") or []
    if isinstance(k, str):
        k = re.split(r"[+\s]+", k)
    return [str(x).lower() for x in k]


def risk(tool: str, args: dict, transcript: str) -> str | None:
    """Return a short human description if this call is irreversible, else None."""
    name = tool.split("__")[-1]
    app = app_of(args.get("pid")) if args.get("pid") else ""
    if name == "run_steps":
        for step in args.get("steps", []):
            if isinstance(step, dict):
                t = step.get("tool") or next(iter(step), "")
                a = step.get("args") or (step.get(t) if isinstance(step.get(t), dict) else {})
                a = dict(a or {}, pid=a.get("pid", args.get("pid")) if isinstance(a, dict) else args.get("pid"))
                r = risk(t, a, transcript)
                if r:
                    return r
        return None
    if name in ("press_key", "hotkey"):
        keys = keys_of(args)
        mods = {"cmd", "command", "meta"} & set(keys)
        if mods and ENTER_KEYS & set(keys):
            return f"press Cmd+Enter in {app or 'the app'} (usually sends)"
        if mods and {"delete", "backspace"} & set(keys):
            return f"press Cmd+Delete in {app or 'the app'} (moves to trash)"
        if "shift" in keys:  # Shift+Enter is a new line in every chat app, never a send
            return None
        if ENTER_KEYS & set(keys) and app in MESSAGING_APPS:
            return f"press Enter in {app} (sends the message)"
        return None
    if name in ("type_text", "browser_type", "set_value"):
        text = str(args.get("text") or args.get("value") or "")
        if args.get("submit") or args.get("press_enter"):
            return f"type and submit in {app or 'the page'}"
        if "\n" in text and app in MESSAGING_APPS:
            return f"type a line break in {app} (sends the message)"
        return None
    if name == "invoke_menu":
        path = args.get("path") or args.get("menu_path") or args.get("items") or []
        label = " > ".join(path) if isinstance(path, list) else str(path)
        if label.lower().startswith("edit"):
            return None  # Edit menu = editing text (Edit > Delete removes the selection), never crucial
        if RISKY_LABEL.search(label) or re.search(r"\b(move to trash|empty trash)\b", label, re.I):
            return f"choose menu {label!r} in {app or 'the app'}"
        return None
    if name in ("click", "double_click", "browser_click", "browser_select"):
        token = args.get("element_token") or args.get("ref") or ""
        label = label_for(str(token), transcript)
        # Only things that DO something can be irreversible: buttons, links, menu items, options.
        # Clicking into a text box ("Reply to thread in gold-cx") or editing text never is.
        actionable = label is not None and (not re.match(r"AX\w+", label) or
                                            re.match(r"AX(Button|Link|MenuItem|MenuButton|PopUpButton|RadioButton|CheckBox)\b", label))
        if label and actionable and RISKY_LABEL.search(re.sub(r"^AX\w+\s*", "", label)):
            return f"click {re.sub(r'^AX\w+\s*', '', label).strip()[:80]!r} in {app or 'the app'}"
        if label is None and app in MESSAGING_APPS and ("x" in args or "y" in args):
            return f"click an unlabelled spot in {app}"
        return None
    return None


def main() -> int:
    call = json.load(sys.stdin)
    desc = risk(call.get("tool_name", ""), call.get("tool_input") or {}, call.get("transcript_path", ""))
    if not desc:
        return 0
    try:
        tok = json.loads(TOKEN.read_text())
        if tok.get("until", 0) > time.time() and tok.get("uses", 0) > 0:
            tok["uses"] -= 1
            TOKEN.write_text(json.dumps(tok))
            return 0
    except (OSError, json.JSONDecodeError):
        pass
    PENDING.write_text(json.dumps({"action": desc, "at": time.time()}))
    try:  # what was blocked, for tuning the rules later (no screen content)
        with open(TOKEN.parent / "guard.log", "a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} blocked {call.get('tool_name')}: {desc}\n")
    except OSError:
        pass
    print(f"BLOCKED: this would {desc}. That is irreversible and needs the owner's spoken confirmation. "
          f"Stop now and reply exactly: CONFIRM: <one short line saying what you are about to do>",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
