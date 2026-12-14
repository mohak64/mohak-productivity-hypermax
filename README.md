# Mohak Productivity HyperMax

Small Mac productivity tools I use every day. Each one comes with its full build context and [Claude Code](https://claude.com/claude-code) skills, so you (or Claude) can install, use and extend it.

## Tools

| Tool | What you get | Docs | Skills |
|---|---|---|---|
| **Jadoo** ("Hey Jadoo" voice assistant) | Say "Jadoo, Chrome, monitor", "Jadoo, Paradev, type", "Jadoo, tell Jane that …", or anything else on screen ("open the second result"). Apple on-device speech, Claude Code as the brain, a screen agent for any app, obeys only your voice, asks before anything irreversible | [docs/jadoo.md](docs/jadoo.md) · [design](docs/jadoo-v2-design.md) | `jadoo-setup`, `jadoo-extend` |
| **Window hotkeys** (Raycast) | ⌃↑ full screen · ⌃↓ maximize above the Dock · ⌃⇧↑ move window to monitor · ⌃⇧↓ move window to laptop. Works with any external monitor; nothing hardcoded | [docs/window-hotkeys.md](docs/window-hotkeys.md) | `window-hotkeys-setup`, `window-hotkeys-extend` |

## Quick start

```bash
git clone https://github.com/mohak64/mohak-productivity-hypermax.git
cd mohak-productivity-hypermax
./setup/install-skills.sh          # optional: adds the skills to Claude Code
./setup/install-window-hotkeys.sh  # add --free-ctrl-arrows to take ⌃↑/⌃↓ from Mission Control
./setup/install-jadoo.sh           # Jadoo voice assistant (needs Claude Code CLI + Dictation on)
```

Then follow the printed Raycast steps, or ask Claude Code: *"set up the window hotkeys"*. The `window-hotkeys-setup` skill does all of it, including recording the hotkeys in Raycast.

Requirements: macOS. Window hotkeys: [Raycast](https://www.raycast.com). Jadoo: Claude Code CLI, Xcode command line tools, Python 3.11–3.13, optional [cua-driver](https://cua.ai) for the screen agent.

## Layout

```
jadoo/            Jadoo: listener (Swift menu-bar app), brain (Python), agent + guard
raycast-scripts/   Raycast script commands (register this folder in Raycast)
  lib/             shared helpers the commands call
setup/             install / undo scripts
docs/              one context doc per tool: how it works, why it's built that way, how to test
skills/            Claude Code skills (setup + extend per tool, plus how to add a new tool)
```

## Adding a tool

Follow [skills/add-productivity-tool/SKILL.md](skills/add-productivity-tool/SKILL.md). Every tool ships with code, a context doc, skill(s) and a setup script.
