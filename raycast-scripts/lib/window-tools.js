// Window helpers for the Raycast script commands in this folder.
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

function frontWindow() {
  const proc = Application('System Events').processes.whose({ frontmost: true })[0];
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

function setFullScreen(win, on) {
  win.attributes.byName('AXFullScreen').value = on;
  delay(0.9); // let the macOS full-screen animation finish
}

function screenOf(win, all) {
  const [x, y] = win.position(), [w, h] = win.size();
  const cx = x + w / 2, cy = y + h / 2;
  return all.find(s => cx >= s.x && cx < s.x + s.w && cy >= s.top && cy < s.top + s.h) || all[0];
}

// Fill the screen's width, from just below its menu bar down to just above the Dock.
function maximizeAboveDock(win, scr, inset) {
  win.position = [scr.x, scr.top];
  const [, actualTop] = win.position(); // macOS pushes it below the menu bar if there is one
  const height = scr.top + scr.h - actualTop - inset;
  win.size = [scr.w, height];
  win.position = [scr.x, actualTop];
  return [scr.w, height];
}

function isMaximizedAboveDock(win, scr, inset) {
  const [x, y] = win.position(), [w, h] = win.size();
  const near = (a, b) => Math.abs(a - b) <= 6;
  return near(x, scr.x) && near(w, scr.w) && near(y + h, scr.top + scr.h - inset);
}

function run(argv) {
  const [cmd, arg] = argv;
  const all = screens();
  const inset = dockInset(all);
  const { proc, win } = frontWindow();
  const app = proc.name();

  if (cmd === 'move') {
    const target = arg === 'laptop' ? all.find(s => s.builtin) : all.find(s => !s.builtin);
    if (!target) return 'No ' + arg + ' display connected';
    if (isFullScreen(win)) setFullScreen(win, false);
    const [w, h] = maximizeAboveDock(win, target, inset);
    return app + ' -> ' + target.name + ' (' + w + 'x' + h + ')';
  }

  if (cmd === 'size' && arg === 'full') {
    if (isFullScreen(win)) return app + ' already full screen';
    setFullScreen(win, true);
    return app + ' -> full screen';
  }

  if (cmd === 'size' && arg === 'dock') {
    if (isFullScreen(win)) setFullScreen(win, false);
    const scr = screenOf(win, all);
    const [w, h] = maximizeAboveDock(win, scr, inset);
    return app + ' -> maximized above Dock on ' + scr.name + ' (' + w + 'x' + h + ')';
  }

  if (cmd === 'size') {
    if (isFullScreen(win)) {
      setFullScreen(win, false);
      const scr = screenOf(win, all);
      const [w, h] = maximizeAboveDock(win, scr, inset);
      return app + ' -> maximized above Dock on ' + scr.name + ' (' + w + 'x' + h + ')';
    }
    const scr = screenOf(win, all);
    if (isMaximizedAboveDock(win, scr, inset)) {
      setFullScreen(win, true);
      return app + ' -> full screen on ' + scr.name;
    }
    const [w, h] = maximizeAboveDock(win, scr, inset);
    return app + ' -> maximized above Dock on ' + scr.name + ' (' + w + 'x' + h + ')';
  }

  return 'Usage: window-tools.js move <laptop|monitor> | size <full|dock|toggle>';
}
