---
name: jadoo-extend
description: Change or add Jadoo voice-assistant behaviour in this repo — new commands or phrasings, new actions, app-name mishearings, Slack/contact features, agent abilities, safety (what needs "confirm"), latency. Invoke for "teach jadoo to …", "jadoo misheard X", "add a jadoo command", "jadoo should ask before …", "make jadoo faster", "jadoo did the wrong thing".
---

# Extend Jadoo

Read `docs/jadoo.md` (architecture + "why it's built this way") and `docs/jadoo-v2-design.md` first.

## Where a change belongs
| Want | Change |
|---|---|
| A new phrasing of an existing action, instant | `fastpath.py` (`app_first_plan` for "<app>, <action>", or a pattern in `fast_plan`) |
| Speech mishears an app name | `ALIASES` in `fastpath.py` + the mishearing note in `planner.py`'s prompt |
| Mishears "Jadoo" | `WAKE` (`server.py`) and `wakeHint` (`listener/main.swift`, needs rebuild) |
| A new fixed action | function in `actions.py` + `ACTIONS` + `ACTION_NAMES`/schema/prompt in `planner.py`; if it can be irreversible, add a rule to `plan_risk` (`server.py`) |
| Something open-ended on screen | nothing — tier 2 agent handles it; improve `agent.py`'s `SYSTEM_PROMPT` or `SAFE_TOOLS` |
| What needs confirmation | `RISKY_LABEL` / `MESSAGING_APPS` / `risk()` in `guard.py` (agent) and `plan_risk` (tiers 0/1): keep them consistent |
| New mode (like typing) | `Brain.handle` in `server.py`; listener must send non-wake phrases in that mode (`main.swift` guard list) and show an icon |

## Rules
1. **Safety first**: anything that sends, submits, deletes, merges, pays or touches prod needs the spoken "confirm", in every tier. Never widen `SAFE_TOOLS` with `run_script`, `kill_app`, downloads/uploads or installs.
2. **Fast path before Claude, Claude before agent.** Don't send simple commands to tier 2.
3. **Silent on success.** Speak only to ask or report failure (the mic hears Jadoo's own voice; `is_echo` is a backstop).
4. **Name the target app's process** for window/keyboard actions; never act on "whatever is in front" unless the person said "this".
5. **No private data in the repo**: contacts, IDs, tokens live in `~/.jadoo/`.
6. Never restart Jadoo while the owner is using it: wait for `/health` mode `command` and a quiet listener log.
7. Swift changes need `setup/build-jadoo-listener.sh` + `launchctl kickstart -k gui/$(id -u)/dev.hypermax.jadoo`; Python changes only a brain restart (`kill $(pgrep -f "brain/server[.]py")`).

## Test (every change)
- `./setup/test-jadoo.sh` must pass; add a test case in `jadoo/tests/test_jadoo.py` for every new phrasing or bug.
- Plans: `cd jadoo/brain && ../.venv/bin/python -c "from fastpath import fast_plan; print(fast_plan('<phrase>', {'running_apps': ['Slack']}))"`; tier 1: `jadoo/bin/jadoo --dry-run "<phrase>"`.
- End to end as the listener would: `curl -s -X POST -H "X-Jadoo-Token: $(cat ~/.jadoo/token)" -d '{"text":"Jadoo, …","source":"voice"}' http://127.0.0.1:47823/utterance`, then read `~/.jadoo/jadoo.log`.
- Irreversible paths: only in the owner's own Slack DM or a scratch TextEdit doc; verify by reading the app back (cua-driver `get_window_state … query`), never from Jadoo's own log. Check "no" cancels and "confirm" runs exactly once.
- Guard: pipe JSON tool calls into `guard.py` (exit 2 = blocked) for both a risky and a harmless variant.
- Talking *about* Jadoo must stay silent; add such sentences to your checks.
