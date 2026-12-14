// Window helpers for the Raycast script commands in this folder.
// Maximizing uses macOS's native Window -> Fill when available (see docs/window-hotkeys.md).
//
//   osascript -l JavaScript window-tools.js move laptop    front window -> built-in display, maximized above the Dock
//   osascript -l JavaScript window-tools.js move monitor   front window -> external display, maximized above the Dock
//   osascript -l JavaScript window-tools.js size toggle    cycle: normal -> maximized above Dock -> macOS full screen -> maximized above Dock
//   osascript -l JavaScript window-tools.js size full      macOS full screen (hides Dock and menu bar)
//   osascript -l JavaScript window-tools.js size dock      maximized, stopping above the Dock (leaves full screen if needed)
//
// Nothing about the displays is hardcoded: every run reads the current screens, which one is
// the built-in laptop panel, where the menu bar and Dock are, and the Dock size. So any external
// monitor (home, office, curved/ultrawide, different resolution or arrangement) works as-is.
ObjC.import('AppKit');
ObjC.import('CoreGraphics');

function screens() {
  const ns = $.NSScreen.screens;
  // Window positions use a top-left origin anchored at the primary screen (index 0).
  const primaryH = ns.objectAtIndex(0).frame.size.height;
  const out = [];
  for (let i = 0; i < ns.count; i++) {
    const s = ns.objectAtIndex(i);
    const id = ObjC.unwrap(s.deviceDescription.objectForKey('NSScreenNumber'));
    const f = s.frame, v = s.visibleFrame;
    out.push({
      name: s.localizedName.js,
      builtin: !!$.CGDisplayIsBuiltin(id),
      x: f.origin.x,
      top: primaryH - (f.origin.y + f.size.height),
      w: f.size.width,
      h: f.size.height,
      bottomInset: v.origin.y - f.origin.y, // > 0 only on the display currently showing the Dock
    });
  }
  return out;
}

// Height to keep free at the bottom so the Dock stays reachable (0 if the Dock auto-hides).
function dockInset(all) {
  const app = Application.currentApplication();
  app.includeStandardAdditions = true;
  const read = (k) => { try { return app.doShellScript('defaults read com.apple.dock ' + k); } catch (e) { return ''; } };
  if (read('autohide') === '1') return 0;
  const measured = Math.max(0, ...all.map(s => s.bottomInset));
  if (measured > 20) return measured;
  const tile = parseFloat(read('tilesize')) || 48;
  return Math.round(tile + 14);
}

// Target process: the frontmost app by default, or a named process when the caller passes
// --process "<System Events process name>" (Jadoo does, so "move Cursor" never moves
// whatever else happens to be in front).
let TARGET_PROCESS = null;

function frontWindow() {
  const se = Application('System Events');
  const proc = TARGET_PROCESS ? se.processes.byName(TARGET_PROCESS) : se.processes.whose({ frontmost: true })[0];
  // windows[0] is not always the real window (e.g. in full screen an app can expose a thin
  // title-bar window first), so prefer the app's main window, then its largest window.
  const wins = proc.windows();
  const attr = (w, n) => { try { return w.attributes.byName(n).value(); } catch (e) { return null; } };
  let win = wins.find(w => attr(w, 'AXMain') === true);
  if (!win) {
    const area = (w) => { try { const [a, b] = w.size(); return a * b; } catch (e) { return 0; } };
    win = wins.slice().sort((a, b) => area(b) - area(a))[0];
  }
  return { proc, win };
}

function isFullScreen(win) {
  try { return win.attributes.byName('AXFullScreen').value() === true; } catch (e) { return false; }
}

function frameOf(win) {
  try { return JSON.stringify([win.position(), win.size()]); } catch (e) { return ''; }
}

// Toggle macOS full screen and wait until the animation has really finished: the flag has
// flipped AND the frame has stopped changing. A fixed delay is not enough. Chrome takes well
// over a second to leave full screen and then macOS restores its old frame, which would undo
// any resize done before that.
// Returns a FRESH window reference: entering/leaving full screen adds or removes helper windows
// (Chrome has 4 in full screen, 1 outside), so the old index-based reference can go stale.
function setFullScreen(win, on) {
  win.attributes.byName('AXFullScreen').value = on;
  let last = '', stable = 0, cur = win;
  for (let i = 0; i < 40 && stable < 3; i++) { // up to ~6 s
    delay(0.15);
    try { cur = frontWindow().win; } catch (e) { continue; }
    const f = frameOf(cur);
    stable = (isFullScreen(cur) === on && f !== '' && f === last) ? stable + 1 : 0;
    last = f;
  }
  return cur;
}

function screenOf(win, all) {
  const [x, y] = win.position(), [w, h] = win.size();
  const cx = x + w / 2, cy = y + h / 2;
  return all.find(s => cx >= s.x && cx < s.x + s.w && cy >= s.top && cy < s.top + s.h) || all[0];
}

// Fill the screen's width, from just below its menu bar down to just above the Dock.
// macOS, not our maths, decides the final limits, and asking for even 1pt more than it allows
// makes some apps (Chrome) get shrunk AND shifted. Some apps (Chrome again) also apply a resize
// a moment later, so every check waits briefly before reading back.
//  1. put the window at the screen's top-left; macOS moves it below the menu bar -> real top
//  2. ask for the ideal height down to the Dock, wait, read back:
//       - accepted exactly                    -> done
//       - top unchanged but height trimmed    -> macOS's limit; use it
//       - window shifted (Chrome's reaction)  -> ask for 1pt less and try again
function maximizeAboveDock(win, scr, inset) {
  const near = (a, b) => Math.abs(a - b) <= 1;
  win.position = [scr.x, scr.top];
  delay(0.1);
  const [, top] = win.position();
  let cand = scr.top + scr.h - inset - top;
  let w = scr.w, h = cand;
  for (let i = 0; i < 12; i++) {
    win.position = [scr.x, top];
    win.size = [scr.w, cand];
    win.position = [scr.x, top];
    delay(0.2);
    const [x1, y1] = win.position(), [w1, h1] = win.size();
    w = w1; h = h1;
    if (near(x1, scr.x) && near(y1, top) && near(h1, cand)) break; // accepted
    if (near(x1, scr.x) && near(y1, top) && h1 < cand) { cand = h1; continue; } // trimmed: re-apply to settle
    cand -= 1; // shifted: we asked for too much
  }
  return [w, h];
}

// Wait until the window's frame stops changing (apps like Chrome resize asynchronously,
// especially after crossing between a Retina and a non-Retina display).
function waitStable(win, maxSeconds) {
  let last = '', stable = 0;
  for (let i = 0; i < maxSeconds / 0.1 && stable < 2; i++) {
    delay(0.1);
    const f = frameOf(win);
    stable = (f !== '' && f === last) ? stable + 1 : 0;
    last = f;
  }
}

// Preferred maximize: macOS's own Window -> Fill (macOS 15+, shortcut fn+ctrl+F). It fills the
// screen the window is on, keeps the Dock and menu bar visible, and every app respects it
// (Chrome included, which fights manual Accessibility resizes). Returns false if the front
// app's Window menu has no enabled "Fill" item, so the caller can fall back.
function fillViaMenu(proc) {
  try {
    const item = proc.menuBars[0].menuBarItems.byName('Window').menus[0].menuItems.byName('Fill');
    if (!item.exists() || !item.enabled()) return false;
    item.click();
    return true;
  } catch (e) { return false; }
}

// Maximize above the Dock on the screen the window is on: native Fill if possible, else manual.
function fill(proc, win, scr, inset) {
  if (fillViaMenu(proc)) {
    waitStable(win, 1.5);
    const [w, h] = win.size();
    return [w, h];
  }
  return maximizeAboveDock(win, scr, inset);
}

// Move the window onto another display first (smaller than the screen, centred), let it
// settle there, then maximize. Maximizing straight across displays leaves Chrome short.
function moveTo(proc, win, scr, inset) {
  const w = Math.round(scr.w * 0.8), h = Math.round((scr.h - inset) * 0.8);
  win.size = [Math.min(w, win.size()[0]), Math.min(h, win.size()[1])];
  win.position = [Math.round(scr.x + (scr.w - w) / 2), Math.round(scr.top + (scr.h - h) / 2)];
  waitStable(win, 1.5);
  return fill(proc, win, scr, inset);
}

function isMaximizedAboveDock(win, scr, inset) {
  const [x, y] = win.position(), [w, h] = win.size();
  const near = (a, b) => Math.abs(a - b) <= 6;
  return near(x, scr.x) && near(w, scr.w) && near(y + h, scr.top + scr.h - inset);
}

function run(argv) {
  const pi = argv.indexOf('--process');
  if (pi >= 0) { TARGET_PROCESS = argv[pi + 1]; argv = argv.slice(0, pi).concat(argv.slice(pi + 2)); }
  const [cmd, arg] = argv;
  const all = screens();
  const inset = dockInset(all);
  const front = frontWindow();
  const proc = front.proc;
  let win = front.win;
  const app = proc.name();
  // A minimized window still has a frame, so moving or resizing it "works" but nothing is seen
  // (Jadoo once moved a minimized Chrome to the monitor 3 times). Bring it back first.
  try {
    const m = win.attributes.byName('AXMinimized');
    if (m.value() === true) { m.value = false; delay(0.4); }
  } catch (e) {}

  if (cmd === 'move') {
    const target = arg === 'laptop' ? all.find(s => s.builtin) : all.find(s => !s.builtin);
    if (!target) return 'No ' + arg + ' display connected';
    if (isFullScreen(win)) win = setFullScreen(win, false);
    const [w, h] = screenOf(win, all) === target ? fill(proc, win, target, inset) : moveTo(proc, win, target, inset);
    return app + ' -> ' + target.name + ' (' + w + 'x' + h + ')';
  }

  if (cmd === 'size' && arg === 'full') {
    if (isFullScreen(win)) return app + ' already full screen';
    setFullScreen(win, true);
    return app + ' -> full screen';
  }

  // A comfortable window: 2/3 of the screen, centred, on the window's current screen.
  if (cmd === 'size' && arg === 'center') {
    if (isFullScreen(win)) win = setFullScreen(win, false);
    const scr = screenOf(win, all);
    const usable = scr.h - inset - 25;  // below the menu bar, above the Dock
    const w = Math.round(scr.w * 0.67), h = Math.round(usable * 0.75);
    win.size = [w, h];
    win.position = [Math.round(scr.x + (scr.w - w) / 2), Math.round(scr.top + 25 + (usable - h) / 2)];
    waitStable(win, 1.0);
    const [w1, h1] = win.size();
    return app + ' -> centred on ' + scr.name + ' (' + w1 + 'x' + h1 + ')';
  }

  if (cmd === 'size' && arg === 'dock') {
    if (isFullScreen(win)) win = setFullScreen(win, false);
    const scr = screenOf(win, all);
    const [w, h] = fill(proc, win, scr, inset);
    return app + ' -> maximized above Dock on ' + scr.name + ' (' + w + 'x' + h + ')';
  }

  if (cmd === 'size') {
    if (isFullScreen(win)) {
      win = setFullScreen(win, false);
      const scr = screenOf(win, all);
      const [w, h] = fill(proc, win, scr, inset);
      return app + ' -> maximized above Dock on ' + scr.name + ' (' + w + 'x' + h + ')';
    }
    const scr = screenOf(win, all);
    if (isMaximizedAboveDock(win, scr, inset)) {
      setFullScreen(win, true);
      return app + ' -> full screen on ' + scr.name;
    }
    const [w, h] = fill(proc, win, scr, inset);
    return app + ' -> maximized above Dock on ' + scr.name + ' (' + w + 'x' + h + ')';
  }

  return 'Usage: window-tools.js move <laptop|monitor> | size <full|dock|center|toggle>';
}
