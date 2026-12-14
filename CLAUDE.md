# Mohak Productivity HyperMax

Personal macOS productivity tools, shared publicly. Read `README.md` for the tool list.

- Each tool = code + `docs/<tool>.md` + `skills/<tool>-*/SKILL.md` + `setup/` script. Follow `skills/add-productivity-tool/SKILL.md` when adding or changing one, and keep the doc's "why it's built this way" section current.
- The repo is **public**: no personal paths (`/Users/...`), usernames, emails, tokens or employer details in any file.
- Window hotkeys: all logic is in `raycast-scripts/lib/window-tools.js`; Raycast scripts are thin wrappers. Never hardcode display sizes; detect at run time. See `skills/window-hotkeys-extend/SKILL.md`.
- Test for real on the Mac (run the script, inspect window state) before saying something works. Put any windows you moved for testing back where they were.
- Anything that changes macOS settings is opt-in and has an undo script.
- Jadoo: run `./setup/test-jadoo.sh` before committing anything under `jadoo/`; read `docs/jadoo.md` first.
