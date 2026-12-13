# Window hotkeys

Four keyboard shortcuts that move and size the front window on a Mac with a laptop screen plus one external monitor.

| Hotkey | Raycast command | What it does |
|---|---|---|
| ⌃↑ | Window Full Screen | macOS full screen: hides the Dock and menu bar |
| ⌃↓ | Window Maximize (Dock visible) | Fills the screen but stops above the Dock; also leaves full screen |
| ⌃⇧↑ | Window to Monitor | Moves the window to the external monitor and maximizes it above the Dock |
| ⌃⇧↓ | Window to Laptop | Moves the window to the built-in screen and maximizes it above the Dock |

## Files

```
raycast-scripts/
  window-full-screen.sh      Raycast script command → lib/window-tools.sh size full
  window-maximize.sh         Raycast script command → lib/window-tools.sh size dock
  window-to-monitor.sh       Raycast script command → lib/window-tools.sh move monitor
  window-to-laptop.sh        Raycast script command → lib/window-tools.sh move laptop
  lib/window-tools.sh        runs window-tools.js with osascript
  lib/window-tools.js        all the logic (JavaScript for Automation, JXA)
setup/
  install-window-hotkeys.sh  prerequisites + optional freeing of ⌃↑/⌃↓
  restore-ctrl-arrows.sh     gives ⌃↑/⌃↓ back to Mission Control
```

Each `.sh` in `raycast-scripts/` is a [Raycast Script Command](https://github.com/raycast/script-commands): the `# @raycast.*` comments are its metadata. Raycast picks up every script in a folder you register as a Script Directory. `lib/` is a subfolder, so Raycast ignores it.

## How it works

`window-tools.js` runs with `osascript -l JavaScript` and uses two macOS APIs:

- **AppKit `NSScreen`** to list the displays: frame, visible frame (without the menu bar and Dock), name. `CGDisplayIsBuiltin` tells which one is the laptop panel.
- **System Events (Accessibility)** to read and set the front window's position, size and `AXFullScreen`.

Every run reads the current state from scratch. Nothing about the displays is hardcoded, so the same scripts work with any monitor: different sizes, a curved or ultrawide panel, either side of the laptop, or set as the main display.

### Coordinates

`NSScreen` frames have their origin at the bottom-left of the primary screen (`NSScreen.screens[0]`). Window positions from System Events have their origin at the top-left. The conversion is `top = primaryHeight − (frame.y + frame.height)`.

### "Maximize above the Dock"

1. Place the window at the screen's top-left. macOS pushes it below that screen's menu bar if there is one. Read the position back to get the real top.
2. Height = screen bottom − real top − Dock inset. Width = screen width.

**Dock inset:** the largest bottom inset any screen reports. The Dock only reserves space on the screen it's currently on, and it moves to whichever screen you hover at the bottom of. If no screen reports one, it falls back to `tilesize + 14` from `defaults read com.apple.dock`. If the Dock auto-hides, the inset is 0.

### Full screen

`AXFullScreen = true` on the window, followed by a 0.9 s pause for the animation.

## Why it's built this way (things tried that failed)

1. **Raycast deep links** (`raycast://extensions/raycast/window-management/next-display`, then `.../maximize`): opened from a script, they show a confirmation prompt instead of running, and "next display" toggles rather than targeting a screen. Dropped in favour of direct Accessibility calls.
2. **A normal window can't cover a visible Dock.** On the screen showing the Dock, macOS clamps any Accessibility resize so the window stops above it (Chrome and Electron apps alike: 1920×962 on a 1080p monitor). So "completely maximized" is real macOS full screen, not a bigger normal window.
3. **"Laptop" ≠ `screens[0]`.** `screens[0]` is whichever display has the menu bar, and that may be the external monitor (common in an office setup). The built-in panel is found with `CGDisplayIsBuiltin`.
4. **`windows[0]` isn't always the real window.** In full screen, Electron apps (Paradev, VS Code, Slack…) expose a 33-pt title-bar window first. The script picks the window whose `AXMain` is true, falling back to the largest.
5. **The menu bar on a secondary display** isn't reflected in its `visibleFrame`, but macOS still keeps windows 30 pt below the top. Reading the position back after placing the window handles this without guessing.
6. **⌃↑ / ⌃↓ belong to Mission Control / App Exposé** by default. The system shortcut wins, so it has to be turned off (symbolic hotkeys 32–35; see `setup/install-window-hotkeys.sh`).

## Permissions

- **Raycast** needs Accessibility. It runs the scripts, so their System Events calls are attributed to Raycast.
- The first run may ask whether Raycast may control **System Events** (Automation). Allow it.
- To run the scripts from a terminal, that terminal app needs Accessibility too.

## Testing from a terminal

```bash
cd raycast-scripts
./window-to-monitor.sh; ./window-full-screen.sh; ./window-maximize.sh; ./window-to-laptop.sh
# inspect the front window
osascript -l JavaScript -e 'const p=Application("System Events").processes.whose({frontmost:true})[0];
  JSON.stringify(p.windows().map(w=>[w.position(),w.size(),w.attributes.byName("AXFullScreen").value()]))'
```

Expected on a 1512×982 laptop + 1920×1080 monitor with an 87-pt Dock: laptop maximize `1512×862` at y 33; monitor maximize `1920×962`; full screen `AXFullScreen: true`.

## Limits

- Built for one external monitor. With two or more, "monitor" means the first non-built-in screen macOS lists.
- An app with a minimum or maximum window size, or one that refuses Accessibility resizing, keeps its own limits.
- A window in full screen lives in its own Space. The move commands take it out of full screen first.
