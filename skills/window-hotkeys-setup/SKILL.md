---
name: window-hotkeys-setup
description: Install the Raycast window hotkeys from this repo on a Mac — ⌃↑ full screen, ⌃↓ maximize above the Dock, ⌃⇧↑ move to monitor, ⌃⇧↓ move to laptop — including Raycast install, freeing ⌃↑/⌃↓ from Mission Control, registering the script directory and recording the hotkeys in Raycast Settings. Invoke for "set up window hotkeys", "install the window shortcuts", "move window to monitor shortcut", "set up hypermax on this Mac", or when the hotkeys stopped working.
---

# Set up the window hotkeys

Read `docs/window-hotkeys.md` for what the hotkeys do and how they're built. This skill installs them end to end. Find the repo root with `git rev-parse --show-toplevel` from this skill's folder, and call it `$REPO` below.

Postcondition: in Raycast Settings → Extensions, searching "Window" shows the four script commands with these hotkeys, and pressing ⌃⇧↑ in any app moves its window to the external monitor.

## 1. Prerequisites (shell)

```bash
$REPO/setup/install-window-hotkeys.sh --free-ctrl-arrows
```

- This installs Raycast with Homebrew if it's missing, and makes the scripts executable.
- `--free-ctrl-arrows` turns off macOS Mission Control (⌃↑) and App Exposé (⌃↓). **Ask the person first.** They lose those two keys (the trackpad swipe and F3 still work). Undo with `setup/restore-ctrl-arrows.sh`. If they say no, pick other keys for the two size commands in step 3, for example ⌃⌥↑ / ⌃⌥↓.

## 2. Check the scripts work before touching Raycast

The terminal running you needs Accessibility (System Settings → Privacy & Security → Accessibility). Then:

```bash
cd $REPO/raycast-scripts && ./window-maximize.sh && ./window-to-monitor.sh && ./window-to-laptop.sh
```

Each prints e.g. `Terminal -> maximized above Dock on Built-in Retina Display (1512x862)`. `osascript is not allowed assistive access (-1719)` means the terminal still needs Accessibility. Don't continue until this passes, because otherwise you can't tell a script problem from a Raycast problem.

## 3. Register in Raycast and record the hotkeys

Raycast keeps hotkeys in its own encrypted database. There's no file or CLI for them, so this happens in Raycast Settings. If the person would rather do it themselves, print the steps from `install-window-hotkeys.sh` and stop. Otherwise drive the UI yourself:

| Step | How (tested to work) |
|---|---|
| Open Settings | `osascript`: make the Raycast process frontmost, then `keystroke "," using command down` |
| Extensions tab, `+` → Add Script Directory | Click the tab, then the `+` button (Cua Driver `click` with pixel coordinates from a fresh `get_window_state` screenshot). Type `Add Script Directory` into the popup's search, then press Return |
| Choose the folder | The macOS file picker **ignores Cua Driver input**. Use System Events instead: `keystroke "g" using {command down, shift down}` if "Go to Folder" isn't already open, `keystroke "<REPO>/raycast-scripts"`, `key code 36` (Return) to go there, then `key code 36` again to press Open. A "Directory added" toast confirms it |
| Find the commands | Click the Extensions search field, `keystroke "a" using command down`, `keystroke "Window "` |
| Record each hotkey | Click that row's "Record Hotkey" cell, then send the combination with System Events, e.g. `key code 126 using {control down}` for ⌃↑. Key codes: ↑ 126, ↓ 125 |

| Command | Hotkey | System Events |
|---|---|---|
| Window Full Screen | ⌃↑ | `key code 126 using {control down}` |
| Window Maximize (Dock visible) | ⌃↓ | `key code 125 using {control down}` |
| Window to Monitor | ⌃⇧↑ | `key code 126 using {control down, shift down}` |
| Window to Laptop | ⌃⇧↓ | `key code 125 using {control down, shift down}` |

Screenshot after each hotkey and check that the Hotkey column shows the symbols, not "Record Hotkey". Close Settings with ⌘W.

Cua Driver tips: it needs both Accessibility and Screen Recording (`cua-driver permissions status`). Its element tokens for Raycast often come back `stale_element_token`, so use pixel clicks from a fresh screenshot. `type_text` doesn't reach Raycast's popups or the file picker; System Events `keystroke` does.

## 4. Verify with real key presses

Bring a normal app window to the front, then for each key:

```bash
osascript -e 'tell application "System Events" to key code 126 using {control down, shift down}'; sleep 2
osascript -l JavaScript -e 'const p=Application("System Events").processes.whose({frontmost:true})[0];
  JSON.stringify([p.name(), p.windows().map(w=>[w.position(),w.size(),w.attributes.byName("AXFullScreen").value()])])'
```

Expected: ⌃⇧↑ gives a negative or offset x on the monitor at full width; ⌃↑ gives `AXFullScreen` true; ⌃↓ gives false, full width, ending above the Dock; ⌃⇧↓ puts it back on the laptop. If a key does nothing, check whether macOS or another app still owns that shortcut. If a macOS dialog appears, the person has to answer it, since permission prompts are theirs to decide.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| ⌃↑ opens Mission Control | Step 1 skipped. Run with `--free-ctrl-arrows` |
| Hotkey does nothing, script works from the terminal | Raycast lacks Accessibility, or the System Events automation prompt was denied: System Settings → Privacy & Security → Automation → Raycast → System Events |
| Window stops above the Dock even with "full" | Expected for a normal window. Real full screen is ⌃↑ |
| Wrong screen counted as the laptop | Shouldn't happen (uses `CGDisplayIsBuiltin`). Check with `NSScreen.screens` + `CGDisplayIsBuiltin` |
