---
name: window-hotkeys-extend
description: Change or add window-management behaviour in this repo's Raycast window hotkeys (raycast-scripts/lib/window-tools.js) — e.g. left/right halves, centre, a third monitor, a different Dock rule, or fixing a window that moves wrong. Invoke for "add a hotkey to snap left", "make the maximize leave a gap", "support two monitors", "window goes to the wrong screen", "change what ⌃↓ does".
---

# Extend the window hotkeys

Read `docs/window-hotkeys.md` first. Its "Why it's built this way" section lists six traps that were each hit once already.

## Rules

1. **One helper.** All logic lives in `raycast-scripts/lib/window-tools.js`. A new behaviour is a new `cmd`/`arg` branch in `run()`, plus a thin Raycast script in `raycast-scripts/` that calls `"$(dirname "$0")/lib/window-tools.sh" <cmd> <arg>`. Don't copy the screen or Dock logic into a second file.
2. **Nothing hardcoded about displays.** Read everything from `screens()` / `dockInset()` on every run. The same scripts must work with any monitor, including different home and office monitors.
3. **Find the laptop with `builtin`**, never with `screens[0]`.
4. **Get windows through `frontWindow()`**, which picks the real window, not a full-screen title-bar helper.
5. **Place, then read back.** macOS clamps positions below menu bars and above a visible Dock. Set the position, read it back, then size from the real value (see `maximizeAboveDock`).

## Adding a command

1. Add the branch in `run()` and a short usage line in the header comment.
2. Create `raycast-scripts/<name>.sh` from an existing one: copy `window-maximize.sh` and change `@raycast.title`, `@raycast.icon`, `@raycast.description` and the last line. Then `chmod +x`.
3. Raycast picks it up automatically from the registered directory. Record its hotkey with the method in `window-hotkeys-setup` step 3. Check first that macOS doesn't already use the key (System Settings → Keyboard → Keyboard Shortcuts).
4. Update the table in `docs/window-hotkeys.md` and in `README.md`.

## Testing

Run the script from a terminal (it needs Accessibility) on **both** screens, and from a full-screen window, then inspect the result:

```bash
osascript -l JavaScript -e 'const p=Application("System Events").processes.whose({frontmost:true})[0];
  JSON.stringify(p.windows().map(w=>[w.position(),w.size(),w.attributes.byName("AXFullScreen").value()]))'
```

Also try an Electron app (VS Code, Slack) and a native one (Finder, Notes). They differ in full-screen window lists and resize clamping. Put any window you used for testing back where it was.

Useful probes:

```bash
# displays: name, built-in, frames
osascript -l JavaScript -e 'ObjC.import("AppKit");ObjC.import("CoreGraphics");const s=$.NSScreen.screens;let o=[];
  for(let i=0;i<s.count;i++){const x=s.objectAtIndex(i),id=ObjC.unwrap(x.deviceDescription.objectForKey("NSScreenNumber"));
  o.push([x.localizedName.js,$.CGDisplayIsBuiltin(id),[x.frame.origin.x,x.frame.origin.y,x.frame.size.width,x.frame.size.height],
  [x.visibleFrame.origin.x,x.visibleFrame.origin.y,x.visibleFrame.size.width,x.visibleFrame.size.height]])}JSON.stringify(o)'
# Dock
for k in orientation autohide tilesize; do echo "$k=$(defaults read com.apple.dock $k 2>/dev/null)"; done
```

The Dock on the left or right isn't handled yet (only the bottom inset is subtracted). If someone needs it, read `orientation` and subtract from the width instead.
