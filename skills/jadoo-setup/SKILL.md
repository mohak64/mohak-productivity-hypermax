---
name: jadoo-setup
description: Install, repair or reconfigure Jadoo, this repo's "Hey Jadoo" voice assistant for macOS (menu-bar listener + brain + Claude Code screen agent). Covers prerequisites, permissions (Microphone, Speech, Dictation, Accessibility for Jadoo AND Python, cua-driver), voice enrollment, Slack contacts, and diagnosing "it didn't react" / "it keeps asking for permission". Invoke for "set up jadoo", "jadoo isn't working", "jadoo needs permission", "enroll my voice", "add a slack contact to jadoo".
---

# Set up / fix Jadoo

Read `docs/jadoo.md` first (what it does, how, and the traps already hit). Repo root: `git rev-parse --show-toplevel`.

Postcondition: 🎙 in the menu bar; `jadoo/bin/jadoo "chrome monitor"` moves Chrome; saying "Jadoo, Chrome, laptop" does the same.

## 1. Prerequisites
- macOS 13+, Claude Code CLI signed in (`claude --version`), Xcode command line tools (`xcrun --find swiftc`), Python 3.11–3.13 (`brew install python@3.13`).
- **Dictation ON**: System Settings > Keyboard > Dictation (add English (India) or the owner's accent). Without it recognition fails with `Siri and Dictation are disabled` in `~/.jadoo/listener.log`.
- For the screen agent: cua-driver (`/bin/bash -c "$(curl -fsSL https://cua.ai/driver/install.sh)"`, ask first) with Accessibility + Screen Recording (`cua-driver permissions status`).

## 2. Install
```bash
./setup/install-jadoo.sh          # venv + deps, builds Jadoo.app, LaunchAgent, starts it
./setup/install-jadoo.sh --remove # stop + remove login item (keeps ~/.jadoo)
```

## 3. Permissions (the usual source of "it doesn't work")
The person grants these; you open the right pane (`open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"`) and verify:
| Who | Needs | Check |
|---|---|---|
| Jadoo.app | Microphone, Speech Recognition | `listening (on-device: true…)` in `~/.jadoo/listener.log` |
| **Python** (the brain runs osascript) | Accessibility, Automation → System Events | `jadoo/bin/jadoo "chrome maximize"` succeeds; failure says `osascript is not allowed assistive access (-25211)` |
| cua-driver | Accessibility, Screen Recording | `cua-driver permissions status` |

`Jadoo needs Accessibility … macOS said: …` in a result = that row is missing. Turning "Jadoo" off/on does **not** fix the Python row. If Jadoo.app was rebuilt with ad-hoc signing, its own entries go stale: `tccutil reset Accessibility dev.hypermax.jadoo` then re-grant (builds signed with an Apple Development identity keep permissions).

## 4. Voice lock
`jadoo/bin/jadoo enroll` → the owner reads ~10 sentences (mix of commands and normal speech), one per breath; a "Tink" per kept sample; ends with "Voice saved". `jadoo/bin/jadoo enroll status` shows calibration (`loo_min` should be > 0.5). Only start enrollment when the owner says they're ready: in that mode Jadoo records instead of obeying (it times out after 60 s idle). Re-enroll: `rm -rf ~/.jadoo/voice` and enroll again.

## 5. Slack contacts
`~/.jadoo/contacts.json` (format: `jadoo/contacts.example.json`; never commit the real one). `slack_team` = the workspace ID (in `~/Library/Application Support/Slack/storage/root-state.json`, a `T…` id). For each person: Slack user ID (`U…`, from a Slack MCP user search or their profile), name, and `say` = how the name sounds and how speech recognition mis-spells it. Channels: `C…` id with `"channel": true`. Changes apply immediately.

## 6. Diagnose
`tail -f ~/.jadoo/listener.log ~/.jadoo/jadoo.log ~/.jadoo/brain.out`
| Log shows | Meaning / fix |
|---|---|
| nothing when speaking | mic/speech permission, Dictation off, or paused (⏸) |
| `heard: …` but no brain line | no wake word recognised: add the mishearing to `WAKE` in `server.py` and `wakeHint` in `main.swift` |
| `brain exited; restarting` | Python error: read `~/.jadoo/brain.out` |
| `ignored (voice mismatch 0.2x)` | voice lock rejected; re-enroll in the room/mic used daily |
| `… has no window to move` | the app didn't open (check it opens by hand) |
| action ran on the wrong app | `--process` must be passed to window-tools (see `actions.py`) |

Restart everything: `launchctl kickstart -k gui/$(id -u)/dev.hypermax.jadoo`. Restart only the brain (picks up Python edits): `kill $(pgrep -f "brain/server[.]py")` — Jadoo restarts it in 2 s.
