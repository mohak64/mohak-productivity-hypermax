"""The only things Jadoo can do on the Mac.

Claude (via the Claude Code CLI) never runs anything itself: it returns a list of actions
from this whitelist, and `run_action` executes each one. Adding a capability = add a function
here + its entry in ACTION_SCHEMA / the system prompt in planner.py.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import shutil
import subprocess
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WINDOW_TOOLS = REPO / "raycast-scripts" / "lib" / "window-tools.sh"


# ---------------------------------------------------------------- helpers

class PermissionMissing(RuntimeError):
    pass


def _osascript(script: str, lang: str = "AppleScript", *args: str) -> str:
    cmd = ["osascript"] + (["-l", "JavaScript"] if lang == "JavaScript" else []) + ["-e", script, *args]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    if out.returncode != 0 and "(-1743)" in out.stderr:
        time.sleep(0.6)  # Automation is sometimes refused right after a restart; it works a moment later
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    if out.returncode != 0:
        err = out.stderr.strip()
        # -1719/-25211: no Accessibility; -1743: not allowed to send Apple events (Automation)
        if any(k in err for k in ("assistive access", "(-1719)", "(-25211)", "(-1743)", "Not authorized to send Apple events")):
            raise PermissionMissing("Jadoo needs Accessibility and Automation permission "
                                    f"(System Settings > Privacy & Security). macOS said: {err[:200]}")
        raise RuntimeError(err or "osascript failed")
    return out.stdout.strip()


_PROC_CACHE: dict[str, str] = {}


def _process_name(app: str) -> str:
    """System Events process name for an app name ("Paradev" runs as process "Superset").
    Cached: the lookup walks every running process (measured 1.2 s) and never changes for an app."""
    if app in _PROC_CACHE:
        return _PROC_CACHE[app]
    js = """
    function run(argv) {
      const name = argv[0];
      const se = Application('System Events');
      let id = null;
      try { id = Application(name).id(); } catch (e) {}
      if (id) { const hit = se.processes.whose({bundleIdentifier: id})(); if (hit.length) return hit[0].name(); }
      return name;
    }"""
    proc = _osascript(js, "JavaScript", app)
    if proc != app or app in ("Slack", "Spotify", "Cursor", "Finder", "Terminal"):
        _PROC_CACHE[app] = proc
    return proc


def _front_and_windows(proc: str) -> tuple[str, int]:
    """One osascript call for 'which app is in front' and 'how many windows does proc have'."""
    out = _osascript(f'''tell application "System Events"
        set f to name of first process whose frontmost is true
        set n to 0
        if exists process "{proc}" then set n to count windows of process "{proc}"
        return f & "|" & n
    end tell''')
    front, _, n = out.rpartition("|")
    return front, int(n or 0)


def _bring_front(app: str, proc: str) -> None:
    """Make the app the one the owner sees. `open -a` from a background app (Jadoo is a menu-bar
    app) often launches it BEHIND the current window on recent macOS, so: activate it, unhide it,
    un-minimise its windows, make its process frontmost and raise its main window."""
    a, p = app.replace('"', ""), proc.replace('"', "")
    _osascript(f'''try
        tell application "{a}" to activate
    end try
    tell application "System Events"
        if exists process "{p}" then
            set visible of process "{p}" to true
            tell process "{p}"
                try
                    repeat with w in windows
                        if value of attribute "AXMinimized" of w is true then set value of attribute "AXMinimized" of w to false
                    end repeat
                end try
                set frontmost to true
                try
                    perform action "AXRaise" of window 1
                end try
            end tell
        end if
    end tell''')


def _activate(app: str, need_window: bool = False) -> str:
    """Open/bring the app forward; returns its System Events process name. With need_window,
    also waits (up to 15 s, e.g. a cold start of Cursor) until the app has a window, so a
    following window action never falls back to some other app's window."""
    proc = _process_name(app)
    try:
        front, wins = _front_and_windows(proc)
        if front == proc and (wins > 0 or not need_window):
            return proc  # already in front: skip `open` and the wait (most commands)
    except PermissionMissing:
        raise
    except RuntimeError:
        pass
    subprocess.run(["open", "-a", app], check=True, capture_output=True, timeout=20)
    started = time.time()
    deadline = started + (15 if need_window else 3)
    next_push = started + 0.5
    while time.time() < deadline:
        if time.time() >= next_push:
            try:  # launched but not in front yet: bring it forward ourselves (again while it starts up)
                _bring_front(app, proc)
            except RuntimeError:
                pass
            next_push = time.time() + 0.8
        try:
            front, wins = _front_and_windows(proc)
            wins = wins if need_window else 1
        except PermissionMissing:
            raise
        except RuntimeError:
            front, wins = "", 0
        if front == proc and wins > 0:
            return proc
        time.sleep(0.1)
    if need_window:
        raise RuntimeError(f"{app} has no window to move")
    try:
        _bring_front(app, proc)  # one last push before giving up
    except RuntimeError:
        pass
    return proc


def _window_tools(*args: str) -> str:
    out = subprocess.run([str(WINDOW_TOOLS), *args], capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or "window-tools failed")
    return out.stdout.strip()


# ---------------------------------------------------------------- actions

def open_app(app: str) -> str:
    proc = _activate(app)
    try:
        front, _ = _front_and_windows(proc)
    except RuntimeError:
        front = ""
    if front != proc:
        _bring_front(app, proc)
        time.sleep(0.3)
        try:
            front, _ = _front_and_windows(proc)
        except RuntimeError:
            front = ""
    # say what really happened: "opened" only when it is the app in front
    return f"opened {app}" if front == proc else f"opened {app}, but {front or 'another app'} stayed in front"


def quit_app(app: str) -> str:
    _osascript(f'tell application "{app}" to quit')
    return f"quit {app}"


def hide_app(app: str) -> str:
    proc = _process_name(app)
    _osascript(f'tell application "System Events" to set visible of process "{proc}" to false')
    return f"hid {app}"


def _front_process() -> str:
    return _osascript('tell application "System Events" to get name of first process whose frontmost is true')


def front_process() -> str:
    try:
        return _front_process()
    except RuntimeError:
        return ""


def process_name(app: str) -> str:
    return _process_name(app)


def move_window(target: str, app: str | None = None) -> str:
    proc = _activate(app, need_window=True) if app else _front_process()
    return _window_tools("move", target, "--process", proc)


HALVES = {"left": "Left", "right": "Right", "top": "Top", "bottom": "Bottom", "top_left": "Top Left",
          "top_right": "Top Right", "bottom_left": "Bottom Left", "bottom_right": "Bottom Right"}


def window_size(mode: str, app: str | None = None) -> str:
    proc = _activate(app, need_window=True) if app else _front_process()
    if mode in HALVES:  # macOS's own Window > Move & Resize, which every app respects
        js = """function run(argv) { const [proc, item] = argv;
          const w = Application('System Events').processes.byName(proc).menuBars[0].menuBarItems.byName('Window').menus[0];
          w.menuItems.byName('Move & Resize').menus[0].menuItems.byName(item).click(); return item; }"""
        _osascript(js, "JavaScript", proc, HALVES[mode])
        return f"{proc} -> {mode.replace('_', ' ')} half" if "_" not in mode else f"{proc} -> {mode.replace('_', ' ')}"
    return _window_tools("size", {"full_screen": "full", "maximize": "dock", "center": "center"}[mode], "--process", proc)


def menu_click(app: str, path: list[str]) -> str:
    """Click a menu item, e.g. app="Paradev", path=["Paradev", "Settings…"]."""
    _activate(app)
    proc = _process_name(app)
    js = """
    function run(argv) {
      const [proc, ...path] = argv;
      const se = Application('System Events');
      let node = se.processes.byName(proc).menuBars[0].menuBarItems.byName(path[0]).menus[0];
      for (let i = 1; i < path.length - 1; i++) node = node.menuItems.byName(path[i]).menus[0];
      // match the last item loosely: "Settings" also finds "Settings…"
      const want = path[path.length - 1].replace(/[.…]+$/, '').toLowerCase();
      const item = node.menuItems().find(m => { try { return (m.name() || '').replace(/[.…]+$/, '').toLowerCase() === want; } catch (e) { return false; } });
      if (!item) throw new Error('menu item not found: ' + path.join(' > '));
      item.click();
      return path.join(' > ');
    }"""
    return "clicked " + _osascript(js, "JavaScript", proc, *path)


KEY_CODES = {"return": 36, "enter": 36, "tab": 48, "space": 49, "delete": 51, "escape": 53, "esc": 53,
             "left": 123, "right": 124, "down": 125, "up": 126}
MODIFIERS = {"cmd": "command down", "command": "command down", "shift": "shift down",
             "ctrl": "control down", "control": "control down", "opt": "option down",
             "option": "option down", "alt": "option down"}


def press_keys(keys: str, app: str | None = None) -> str:
    """keys like "cmd+n", "ctrl+shift+up", "return"."""
    if app:
        _activate(app)
    parts = [p.strip().lower() for p in keys.split("+") if p.strip()]
    mods = [MODIFIERS[p] for p in parts[:-1]]
    key = parts[-1]
    using = f" using {{{', '.join(mods)}}}" if mods else ""
    if key in KEY_CODES:
        _osascript(f'tell application "System Events" to key code {KEY_CODES[key]}{using}')
    else:
        _osascript(f'tell application "System Events" to keystroke {json.dumps(key)}{using}')
    return f"pressed {keys}"


_TRANSIENT_JS = """
function run(argv) {
  ObjC.import('AppKit');
  const pb = $.NSPasteboard.generalPasteboard;
  pb.clearContents;
  pb.setStringForType($(argv[0]), 'public.utf8-plain-text');
  // Clipboard managers (Raycast, Maccy, Paste…) skip items marked transient/concealed, so what
  // Jadoo pastes while typing never fills the owner's clipboard history.
  pb.setStringForType($(''), 'org.nspasteboard.TransientType');
  pb.setStringForType($(''), 'org.nspasteboard.ConcealedType');
  return 'ok';
}"""


def _set_clipboard(text: str | bytes) -> None:
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    subprocess.run(["osascript", "-l", "JavaScript", "-e", _TRANSIENT_JS, text], capture_output=True, timeout=5, check=True)


def type_text(text: str, press_enter: bool = False, app: str | None = None) -> str:
    """Types by pasting (reliable for any characters), then restores the clipboard."""
    if app:
        _activate(app)
    old = subprocess.run(["pbpaste"], capture_output=True).stdout
    _set_clipboard(text)
    _osascript('tell application "System Events" to keystroke "v" using command down')
    time.sleep(0.15)
    if press_enter:
        _osascript('tell application "System Events" to key code 36')
    time.sleep(0.1)
    _set_clipboard(old)
    return "typed text" + (" and pressed Enter" if press_enter else "")


PROMPT_CACHE = Path.home() / ".jadoo" / "prompt-path.json"

# Finds Paradev's agent prompt box (AXTextArea described "Prompt", placeholder "Ask the agent…"),
# focuses and clicks it. Remembers the index path to it, so later calls take ~0.2 s instead of a
# ~3.5 s search of the window's accessibility tree; the cached path is re-checked every time.
_FOCUS_PROMPT_JS = """
function run(argv) {
  const [proc, cached] = argv;
  const se = Application('System Events');
  const p = se.processes.byName(proc);
  const wins = p.windows();
  const isPrompt = el => { try { const r = el.role(); return (r === 'AXTextArea' || r === 'AXTextField') &&
      ((el.description() || '') + ' ' + (el.attributes.byName('AXPlaceholderValue').value() || '')).toLowerCase().match(/prompt|ask the agent/); } catch (e) { return false; } };
  const follow = path => { let el = wins[path[0]]; for (const i of path.slice(1)) el = el.uiElements()[i]; return el; };
  let el = null, path = null;
  if (cached) { try { const c = JSON.parse(cached); const cand = follow(c); if (isPrompt(cand)) { el = cand; path = c; } } catch (e) {} }
  if (!el) {
    const queue = wins.map((w, i) => [w, [i]]);
    let n = 0;
    while (queue.length && n < 6000) {
      const [cur, pth] = queue.shift(); n++;
      if (pth.length > 1 && isPrompt(cur)) { el = cur; path = pth; break; }
      try { cur.uiElements().forEach((c, i) => queue.push([c, pth.concat([i])])); } catch (e) {}
    }
  }
  if (!el) throw new Error('prompt box not found');
  try { el.attributes.byName('AXFocused').value = true; } catch (e) {}
  const [x, y] = el.position(), [w, h] = el.size();
  return JSON.stringify({ path, x: Math.round(x + w / 2), y: Math.round(y + h / 2) });
}"""


_FOCUSED_JS = """
const p = Application('System Events').processes.whose({frontmost: true})[0];
let r = {app: p.name(), role: '', value: null};
try { const f = p.attributes.byName('AXFocusedUIElement').value(); r.role = f.role();
      try { r.value = String(f.value()); } catch (e) {} } catch (e) {}
JSON.stringify(r);"""


def focused_field() -> dict:
    """The front app and its keyboard-focused element: {"app", "role", "value"} (value may be None)."""
    try:
        return json.loads(_osascript(_FOCUSED_JS, "JavaScript"))
    except Exception:
        return {"app": "", "role": "", "value": None}


def focus_prompt(app: str = "Paradev") -> str:
    proc = _activate(app)
    # Fast path (~0.2 s): cua-driver's query search finds the "Prompt" text area directly.
    try:
        pid = int(_osascript(f'tell application "System Events" to get unix id of process "{proc}"'))
        wid = _main_window(pid)
        state = _cua("get_window_state", {"pid": pid, "window_id": wid, "session": "jadoo-prompt",
                                          "query": "Prompt|Ask the agent", "include_screenshot": False})
        row = next((l for l in state.get("tree_markdown", "").splitlines()
                    if re.search(r"AXText(Area|Field)", l) and re.search(r"Prompt|Ask the agent", l)), "")
        m = re.search(r"\[(\d+)\]", row)
        if m:
            _cua("click", {"pid": pid, "window_id": wid, "session": "jadoo-prompt",
                           "element_token": f"{state['snapshot_id']}:{m.group(1)}"})
            if focused_field().get("role") not in ("AXTextArea", "AXTextField"):
                # the background press didn't move the keyboard there (16 Dec: words went nowhere): click for real
                _cua("click", {"pid": pid, "window_id": wid, "session": "jadoo-prompt", "delivery_mode": "foreground",
                               "element_token": f"{state['snapshot_id']}:{m.group(1)}"})
            return f"focused the {app} prompt"
    except Exception:
        pass
    # Fallback (~2-4 s): walk the accessibility tree with JXA (cached path).
    cached = PROMPT_CACHE.read_text() if PROMPT_CACHE.exists() else ""
    found = json.loads(_osascript(_FOCUS_PROMPT_JS, "JavaScript", proc, cached))
    # JXA can't do a positional System Events click; AppleScript can.
    _osascript(f'tell application "System Events" to click at {{{found["x"]}, {found["y"]}}}')
    PROMPT_CACHE.parent.mkdir(exist_ok=True)
    PROMPT_CACHE.write_text(json.dumps(found["path"]))
    return f"focused the {app} prompt"


def start_typing(app: str = "Paradev") -> str:
    """Typing mode: bring the app forward and, for Paradev, click into the agent prompt box,
    so everything the owner says next is typed there until "Jadoo send" / "Jadoo stop"."""
    if app == "Paradev":
        return focus_prompt(app) + "; typing mode on"
    _activate(app)
    return f"typing mode in {app}"


def slack_message(to: str, text: str = "") -> str:
    """Open the Slack DM/channel for a known contact (by Slack ID, so never the wrong person)
    and type the message as a draft. Nothing is sent: the brain switches to typing mode and
    the owner says "send" to press Enter."""
    import contacts
    c = contacts.find(to)
    if not c or not c.get("slack"):  # not in the contacts list: Slack's own quick switcher finds it
        _activate("Slack")
        press_keys("cmd+k")
        time.sleep(0.5)
        type_text(to.lstrip("#"))
        time.sleep(1.2)
        _osascript('tell application "System Events" to key code 36')  # Enter in the switcher opens it
        time.sleep(1.2)
        if text:
            type_text(text)
        return f"opened {to} in Slack via the switcher" + (" and drafted the message" if text else "; dictate the message")
    team = contacts.load().get("slack_team", "")
    kind = "channel" if c.get("channel") or c["slack"].startswith(("C", "G")) else "user"
    subprocess.run(["open", f"slack://{kind}?team={team}&id={c['slack']}"], check=True, timeout=20)
    proc = _process_name("Slack")
    for n in range(40):  # Slack to the front (cold start can take a few seconds)
        if n == 4:  # 0.6 s and still behind: push it forward (a background app's `open` may not)
            try:
                _bring_front("Slack", proc)
            except RuntimeError:
                pass
        try:
            if _osascript('tell application "System Events" to get name of first process whose frontmost is true') == proc:
                break
        except RuntimeError:
            pass
        time.sleep(0.15)
    time.sleep(1.0)  # let the conversation load; the message box gets focus on its own
    if text:
        type_text(text)
    return f"drafted Slack message to {c['name']} (say 'send')"


SLACK_KEYS = {  # Slack's own shortcuts: instant and exact, instead of the screen agent hunting for buttons
    # verified against Slack's Go/History menus on 14 Dec: Activity ⌘⇧M, All Unreads ⌘⇧A, Threads ⌘⇧T, Back ⌘[, Forward ⌘]
    "activity": ["cmd+shift+m"], "unreads": ["cmd+shift+a"], "threads": ["cmd+shift+t"],
    "mark_all_read": ["shift+escape"], "mark_read": ["escape"], "back": ["cmd+["], "forward": ["cmd+]"],
    "edit_last": ["up"],  # in an empty message box: edit your last message in this conversation
    "strikethrough": ["cmd+shift+x"], "bold": ["cmd+b"], "italic": ["cmd+i"], "code": ["cmd+shift+c"],
    "quote": ["cmd+shift+9"], "bullets": ["cmd+shift+8"], "numbered": ["cmd+shift+7"],
}


def slack_do(op: str) -> str:
    """One Slack action by shortcut (see SLACK_KEYS). Never sends anything."""
    menus = {"drafts": ["Go", "Drafts & sent"], "later": ["Go", "Later"]}  # menu items, no shortcut
    if op in menus:
        menu_click("Slack", menus[op])
        return f"Slack: {op}"
    if op not in SLACK_KEYS:
        raise RuntimeError(f"unknown Slack action {op!r}")
    _activate("Slack")
    for k in SLACK_KEYS[op]:
        press_keys(k)
        time.sleep(0.15)
    return f"Slack: {op.replace('_', ' ')}"


def slack_mention(name: str) -> str:
    """Insert a real @-mention in the focused Slack message box: type @handle, let Slack's
    autocomplete open, pick the top suggestion with Tab (never Enter: Enter would send)."""
    import contacts
    c = contacts.find(name.lstrip("@").replace("-", " "))
    if c and c.get("handle"):        # a user group / exact handle from the private contacts
        handle = c["handle"]
    elif c and not c["name"].startswith("#"):
        handle = c["name"].split()[0]  # a person: first name is enough for Slack's suggestions
    else:
        handle = name.lstrip("@").replace(" ", "-")
    type_text("@" + handle)
    time.sleep(1.2)
    press_keys("tab")
    time.sleep(0.2)
    type_text(" ")
    return f"mentioned @{handle}"


POLISH_PROMPT = ("Rewrite this chat message in clear, natural, professional English. Keep the meaning, the "
                 "tone (short and friendly), names and numbers; fix grammar and speech-recognition slips; do "
                 "not add new facts, greetings or sign-offs. Output ONLY the rewritten message.\n\nMessage:\n")


def polish_text() -> str:
    """Fix the grammar of the text in the focused box (a Slack draft, a prompt…): copy it, let
    Claude rewrite it, put it back. Lines starting with "cc" (mentions) are kept and re-tagged as
    real mentions; new lines are Shift+Enter so a chat app never sends."""
    old = subprocess.run(["pbpaste"], capture_output=True).stdout
    try:
        press_keys("cmd+a"); time.sleep(0.1); press_keys("cmd+c"); time.sleep(0.25)
        draft = subprocess.run(["pbpaste"], capture_output=True, text=True).stdout.strip()
    finally:
        _set_clipboard(old)
    if not draft:
        press_keys("right")
        return "nothing to fix: the box is empty"
    lines = draft.splitlines()
    cc = [l for l in lines if re.match(r"\s*cc\b", l, re.I)]
    body = "\n".join(l for l in lines if l not in cc).strip()
    env = {k: v for k, v in os.environ.items() if k != "ELECTRON_RUN_AS_NODE"}
    from models import claude_bin, model
    out = subprocess.run([claude_bin(), "-p", "--model", model("polish"), "--tools", "",
                          "--setting-sources", "", "--no-session-persistence", POLISH_PROMPT + body],
                         capture_output=True, text=True, timeout=60, env=env)
    fixed = out.stdout.strip()
    if out.returncode != 0 or not fixed:
        press_keys("right")
        raise RuntimeError("couldn't rewrite the text")
    press_keys("cmd+a")
    for i, line in enumerate(fixed.splitlines()):
        if i:
            press_keys("shift+return")
        type_text(line)
    for line in cc:  # cc @group: typed again as real mentions
        press_keys("shift+return")
        type_text("cc ")
        for word in line.split()[1:]:
            slack_mention(word) if word.startswith("@") else type_text(word + " ")
    return "rewrote the text"


CLIPBOARD_HISTORY = "raycast://extensions/raycast/clipboard-history/clipboard-history"


def clipboard_history(search: str = "") -> str:
    """Raycast's clipboard history, optionally already filtered ("search clipboard for invoice")."""
    from urllib.parse import quote
    subprocess.run(["open", CLIPBOARD_HISTORY + (f"?fallbackText={quote(search)}" if search else "")], check=True, timeout=10)
    return "opened clipboard history" + (f" searching {search!r}" if search else "")


def clipboard_paste(n: int | str = 1, search: str = "") -> str:
    """Paste the n-th most recent copied item (1 = latest) into the app in front, via Raycast's
    clipboard history (its Enter pastes into the previous app; nothing is sent anywhere)."""
    n = max(1, int(n))
    clipboard_history(search)
    time.sleep(0.9)
    for _ in range(n - 1):
        press_keys("down")
        time.sleep(0.05)
    press_keys("return")
    return f"pasted clipboard item {n}" + (f" matching {search!r}" if search else "")


def open_url(url: str, app: str | None = None) -> str:
    """Open a link, in a given browser when asked ("Google Chrome"), else the default one."""
    subprocess.run(["open", "-a", app, url] if app else ["open", url], check=True, timeout=20)
    if app:
        time.sleep(0.4)
        try:
            _bring_front(app, _process_name(app))  # the new tab is useless behind another window
        except RuntimeError:
            pass
    return f"opened {url[:80]}" + (f" in {app}" if app else "")


LAST_SAID = {"text": "", "at": 0.0}
SPEAKING = Path.home() / ".jadoo" / "speaking"  # epoch until which Jadoo is talking: the listener drops what it hears


def _speaking_until(t: float) -> None:
    try:
        SPEAKING.write_text(f"{t:.2f}")
    except OSError:
        pass


VOICE_LEVEL = 0.20  # Jadoo always speaks at 20% of the Mac's maximum, whatever the system volume
VOICE_NAME = "af_heart"  # Kokoro voice: warm, caring female (others: af_bella, af_nicole, bf_emma)
KOKORO_DIR = Path.home() / ".jadoo" / "models" / "kokoro"
_kokoro = {"model": None, "failed": False}
_speech_lock = threading.Lock()


def _kokoro_model():
    """Kokoro-82M (Apache-2.0) via kokoro-onnx (MIT), fully local. None if not installed."""
    if _kokoro["model"] is None and not _kokoro["failed"]:
        try:
            from kokoro_onnx import Kokoro
            _kokoro["model"] = Kokoro(str(KOKORO_DIR / "kokoro-v1.0.onnx"), str(KOKORO_DIR / "voices-v1.0.bin"))
        except Exception:
            _kokoro["failed"] = True
    return _kokoro["model"]


def _volume_factor() -> float:
    """How much to scale playback so it lands at VOICE_LEVEL of maximum (system 100% -> 0.2)."""
    try:
        system = int(_osascript("output volume of (get volume settings)")) / 100
    except (RuntimeError, ValueError):
        system = 1.0
    return min(1.0, VOICE_LEVEL / max(system, 0.01))


def _speak(text: str) -> None:
    with _speech_lock:  # one sentence at a time, never overlapping
        factor = _volume_factor()
        model = _kokoro_model()
        if model is not None:
            try:
                import soundfile as sf
                samples, sr = model.create(text, voice=VOICE_NAME, speed=1.05, lang="en-us")
                wav = Path(tempfile.gettempdir()) / f"jadoo-say-{os.getpid()}.wav"
                sf.write(str(wav), samples, sr)
                LAST_SAID.update(at=time.time() + len(samples) / sr)  # echo window covers the speech
                _speaking_until(time.time() + len(samples) / sr + 1)
                subprocess.run(["afplay", "-v", f"{factor:.2f}", str(wav)], timeout=120)
                _speaking_until(time.time() + 0.7)  # room echo / recogniser lag after the last word
                wav.unlink(missing_ok=True)
                return
            except Exception:
                pass
        _speaking_until(time.time() + 60)
        subprocess.run(["say", "-r", "210", f"[[volm {factor:.2f}]] {text}"], timeout=120)
        _speaking_until(time.time() + 0.7)


def say(text: str) -> str:
    """Speak quietly in Jadoo's own voice, without blocking the caller."""
    LAST_SAID.update(text=text, at=time.time())  # so the brain can ignore its own voice
    _speaking_until(time.time() + 15)  # until the real length is known (model load + synthesis)
    threading.Thread(target=_speak, args=(text,), daemon=True).start()
    return f"said: {text}"


# ---------------------------------------------------------------- dispatch

def media(command: str, app: str | None = None) -> str:
    """Play/pause/next/previous on Spotify or Apple Music (whichever is running, or the one named),
    and system volume. Instant, no AI."""
    if command in ("volume_up", "volume_down", "mute", "unmute"):
        script = {"volume_up": "set volume output volume ((output volume of (get volume settings)) + 15)",
                  "volume_down": "set volume output volume ((output volume of (get volume settings)) - 15)",
                  "mute": "set volume with output muted", "unmute": "set volume without output muted"}[command]
        _osascript(script)
        return command.replace("_", " ")
    players = [app] if app in ("Spotify", "Music") else ["Spotify", "Music"]
    running = _osascript('tell application "System Events" to get name of every process whose background only is false')
    for player in players:
        if player in running.split(", "):
            verb = {"pause": "pause", "play": "play", "toggle": "playpause", "next": "next track",
                    "previous": "previous track"}[command]
            _osascript(f'tell application "{player}" to {verb}')
            return f"{player}: {verb}"
    if command == "play" and players:
        subprocess.run(["open", "-a", players[0]], timeout=20)
        time.sleep(2)
        _osascript(f'tell application "{players[0]}" to play')
        return f"{players[0]}: play"
    raise RuntimeError("no music app running")


# ---------------------------------------------------------------- Gold CX workflow

CX_STATE = Path.home() / ".jadoo" / "gold-cx.json"
PD_STATE = Path.home() / ".jadoo" / "pagerduty.json"  # same shape, written by the private pagerduty skill
CX_REPO = Path(os.environ.get("JADOO_CX_REPO", Path.home() / "workspace"))
# Tools the per-issue Claude sessions may use without asking: reading Slack/files and saving a Slack
# DRAFT. Anything else (DB queries, logs) Claude Code asks for in the terminal as usual.
CX_TOOLS = ("mcp__claude_ai_Slack__slack_read_channel,mcp__claude_ai_Slack__slack_read_thread,"
            "mcp__claude_ai_Slack__slack_search_public_and_private,mcp__claude_ai_Slack__slack_send_message_draft,"
            "Read,Grep,Glob")
ACT_DIR = Path.home() / ".jadoo" / "activity"
ACT_STATE = Path.home() / ".jadoo" / "activity.json"  # drafts written by the wealth repo's slack-activity skill
_NEW_TERMINAL_JS = (
    'function run(argv) { Application("System Events").processes.byName(argv[0]).menuBars[0]'
    '.menuBarItems.byName("Terminal").menus[0].menuItems.byName("New Terminal").click(); }')


def _cua(tool: str, args: dict, timeout: float = 6) -> dict:
    cua = shutil.which("cua-driver") or str(Path.home() / ".local/bin/cua-driver")
    out = subprocess.run([cua, "call", tool, json.dumps(args)], capture_output=True, text=True, timeout=timeout)
    return json.loads(out.stdout or "{}")


def _main_window(pid: int) -> int:
    wins = _cua("list_windows", {"pid": pid})["windows"]
    return max(wins, key=lambda w: w["bounds"]["width"] * w["bounds"]["height"])["window_id"]


def beekeeper_connect(name: str) -> str:
    """Connect Beekeeper Studio to the saved connection the owner named (matched against
    Beekeeper's own saved list, so renamed/new connections just work): disconnect from another
    one first, select it in the left list, press Connect (what a double-click does)."""
    import beekeeper
    target = beekeeper.match(name)
    if not target:
        raise RuntimeError(f"no saved Beekeeper connection like {name!r}")
    _activate("Beekeeper Studio", need_window=True)
    pid = int(subprocess.run(["pgrep", "-xn", "Beekeeper Studio"], capture_output=True, text=True).stdout.split()[0])
    wins = _cua("list_windows", {"pid": pid})["windows"]
    win = max(wins, key=lambda w: w["bounds"]["width"] * w["bounds"]["height"])
    title = win.get("title", "")
    if title.startswith(target + " - "):
        return f"already connected to {target}"
    if " - Beekeeper Studio" in title and not title.startswith("Beekeeper Studio"):
        menu_click("Beekeeper Studio", ["File", "Disconnect"])  # connected elsewhere: back to the list
        time.sleep(1.5)
    names = beekeeper.saved_names()

    def row_for(label: str) -> bool:  # longest saved name that starts the label is this one
        text = re.sub(r"^link\s+", "", label or "").strip()
        owners = [n for n in names if text.lower().startswith(n.lower() + " ") or text.lower() == n.lower()]
        return bool(owners) and max(owners, key=len) == target

    sess = {"pid": pid, "window_id": win["window_id"], "session": "jadoo-beekeeper", "include_screenshot": False,
            "tree_format": "elements"}
    for _ in range(6):  # the list renders a moment after disconnecting
        st = _cua("get_window_state", dict(sess, query=target.split()[0]), timeout=8)
        rows = [e for e in st.get("elements", []) if e.get("role") in ("AXLink", "AXButton") and row_for(e.get("label", ""))]
        if rows:
            break
        time.sleep(0.5)
    else:
        raise RuntimeError(f"{target} isn't in Beekeeper's connection list")
    _cua("click", {"pid": pid, "window_id": win["window_id"], "session": "jadoo-beekeeper", "element_token": rows[0]["element_token"]})
    time.sleep(0.6)
    st = _cua("get_window_state", dict(sess, query="Connect"), timeout=8)
    btn = [e for e in st.get("elements", []) if e.get("role") == "AXButton" and (e.get("label") or "").strip().lower() == "connect"]
    if not btn:
        raise RuntimeError(f"selected {target} but found no Connect button")
    _cua("click", {"pid": pid, "window_id": win["window_id"], "session": "jadoo-beekeeper", "element_token": btn[0]["element_token"]})
    return f"connecting Beekeeper to {target}"


def _beekeeper_window() -> tuple[int, int]:
    pid = int(subprocess.run(["pgrep", "-xn", "Beekeeper Studio"], capture_output=True, text=True).stdout.split()[0])
    wins = _cua("list_windows", {"pid": pid})["windows"]
    return pid, max(wins, key=lambda w: w["bounds"]["width"] * w["bounds"]["height"])["window_id"]


def _bk_find(pid: int, wid: int, query: str, pattern: str, tries: int = 6, wait: float = 0.5) -> dict:
    """First row of Beekeeper's accessibility tree (markdown form, which keeps tooltips) matching
    the regex `pattern`; returns {"element_token", "line"}."""
    for _ in range(tries):
        st = _cua("get_window_state", {"pid": pid, "window_id": wid, "session": "jadoo-beekeeper", "query": query,
                                       "include_screenshot": False}, timeout=10)
        for line in st.get("tree_markdown", "").splitlines():
            m = re.search(r"\[(\d+)\]", line)
            if m and re.search(pattern, line, re.I):
                return {"element_token": f"{st['snapshot_id']}:{m.group(1)}", "line": line.strip()}
        time.sleep(wait)
    raise RuntimeError(f"Beekeeper: couldn't find {query!r}")


def _bk_click(pid: int, wid: int, el: dict) -> None:
    # Foreground: Electron ignores some background presses (a saved query opened its tab but the
    # tab never became active, so Run ran the wrong tab).
    _cua("click", {"pid": pid, "window_id": wid, "session": "jadoo-beekeeper", "element_token": el["element_token"],
                   "delivery_mode": "foreground"})


def _bk_state(pid: int, wid: int, query: str) -> dict:
    """Elements (with screen frames) + a fresh capture, so a frame can become a pixel click."""
    return _cua("get_window_state", {"pid": pid, "window_id": wid, "session": "jadoo-beekeeper", "query": query,
                                     "tree_format": "elements", "max_image_dimension": 1400}, timeout=12)


def _bk_pixel_click(pid: int, wid: int, st: dict, frame: dict, count: int = 1) -> None:
    """Click the centre of an element's screen frame, in the capture's pixels."""
    wb, scale = st["window_bounds"], st["screenshot_width"] / st["window_bounds"]["width"]
    x = (frame["x"] + frame["w"] / 2 - wb["x"]) * scale
    y = (frame["y"] + frame["h"] / 2 - wb["y"]) * scale
    _cua("click", {"pid": pid, "window_id": wid, "session": "jadoo-beekeeper", "x": round(x), "y": round(y),
                   "count": count, "capture_id": st["capture_id"], "delivery_mode": "foreground"})


def _bk_visible(st: dict, e: dict) -> bool:
    f, wb = e.get("frame") or {}, st["window_bounds"]
    return f.get("w", 0) > 4 and f.get("h", 0) > 4 and wb["x"] <= f["x"] < wb["x"] + wb["width"] and wb["y"] <= f["y"] < wb["y"] + wb["height"]


def beekeeper_query(query: str, connection: str | None = None, scroll_right: bool = False) -> str:
    """Run one of Beekeeper's SAVED queries by voice: connect, double-click it in Saved Queries
    (a single click only selects it), press the visible Run, wait for the results, optionally
    scroll them to the far right. Refuses anything that isn't one read-only SELECT (checked from
    Beekeeper's own copy of the query every time)."""
    import beekeeper
    sql = beekeeper.saved_query(query)
    if sql is None:
        raise RuntimeError(f"no saved Beekeeper query called {query!r}")
    if not beekeeper.read_only(sql):
        raise RuntimeError(f"{query} is not a single read-only SELECT; I won't run it by voice")
    if connection:
        beekeeper_connect(connection)
    _activate("Beekeeper Studio", need_window=True)
    pid, wid = _beekeeper_window()
    st = _bk_state(pid, wid, "SAVED QUERIES")
    if not any((e.get("label") or "") == "SAVED QUERIES" and _bk_visible(st, e) for e in st.get("elements", [])):
        # the icon toggles: clicking it while the panel is open would collapse the sidebar
        _bk_click(pid, wid, _bk_find(pid, wid, "Saved Queries", r'AXLink .*help="Saved Queries"'))
        time.sleep(0.6)
    item_re = re.compile(rf"(?:code )?{re.escape(query)} .* ago", re.I)  # "code msu 2 weeks ago": the list row
    for _ in range(6):
        st = _bk_state(pid, wid, query)
        rows = [e for e in st.get("elements", []) if e.get("role") == "AXLink" and item_re.fullmatch(e.get("label") or "")
                and _bk_visible(st, e)]
        if rows:
            break
        time.sleep(0.5)
    else:
        raise RuntimeError(f"{query} isn't in Beekeeper's Saved Queries list")
    _bk_pixel_click(pid, wid, st, rows[0]["frame"], count=2)  # opens it in a tab and shows that tab
    time.sleep(1.0)
    st = _bk_state(pid, wid, "Run")
    runs = [e for e in st.get("elements", []) if e.get("role") == "AXButton" and (e.get("label") or "").strip() == "Run"
            and _bk_visible(st, e)]
    if not runs:
        raise RuntimeError(f"opened {query} but found no Run button")
    timing = re.compile(r"\d+(?:\.\d+)?m?s")  # status bar run time, e.g. "1904ms"

    def run_time(st: dict) -> str | None:
        vals = [str(e.get("value") or e.get("label") or "") for e in st.get("elements", []) if _bk_visible(st, e)]
        return next((v for v in vals if timing.fullmatch(v)), None)

    before = run_time(_bk_state(pid, wid, "ms"))
    _bk_pixel_click(pid, wid, st, runs[0]["frame"])
    area = None
    for _ in range(60):  # up to ~30 s: the run time in the status bar changes when results arrive
        time.sleep(0.5)
        now = run_time(_bk_state(pid, wid, "ms"))
        if now and now != before:
            area = now
            break
    if scroll_right and area:
        # Wheel events and End don't reach Beekeeper's grid; drag its horizontal scrollbar (just
        # below the last visible row, starting at the grid's left edge) to the window's right edge.
        time.sleep(0.4)
        st = _bk_state(pid, wid, "AXCell|ms")
        cells = [e for e in st.get("elements", []) if e.get("role") == "AXCell" and _bk_visible(st, e)]
        status = [e for e in st.get("elements", []) if _bk_visible(st, e) and timing.fullmatch(str(e.get("value") or e.get("label") or ""))]
        if cells and status:
            wb, scale = st["window_bounds"], st["screenshot_width"] / st["window_bounds"]["width"]
            left = min(c["frame"]["x"] for c in cells) - wb["x"]
            sf = status[0]["frame"]
            y = round((sf["y"] + sf["h"] / 2 - wb["y"] - 25) * scale)  # the scrollbar sits ~25 pt above the status bar
            _cua("drag", {"pid": pid, "window_id": wid, "session": "jadoo-beekeeper", "from_x": round((left + 40) * scale),
                          "from_y": y, "to_x": round((wb["width"] - 4) * scale), "to_y": y, "duration_ms": 400,
                          "delivery_mode": "foreground"})
    return f"ran {query}" + ("" if area else " (results still loading)") + (", scrolled right" if scroll_right else "")


def _activity_items(pid: int, wid: int) -> list[dict]:
    """Slack's Activity list (All tab), newest first: [{"label", "element_token"}]. Each row's
    accessibility label is the whole item: "New mention from X in thread in #gold-cx: … At 1:15 PM." """
    st = _cua("get_window_state", {"pid": pid, "window_id": wid, "include_screenshot": False, "max_elements": 700}, timeout=15)
    lines, items, depth = st.get("tree_markdown", "").splitlines(), [], None
    for line in lines:
        ind = len(line) - len(line.lstrip())
        if depth is None:
            if re.search(r'AXList "All"', line):
                depth = ind
            continue
        if ind <= depth:
            break
        m = re.match(r'\s*- \[(\d+)\] AXGroup "(.*)" \[actions=\[press\]\]$', line)
        if m and ind == depth + 2:
            items.append({"label": m.group(2).replace('\\"', '"'), "element_token": f"{st['snapshot_id']}:{m.group(1)}"})
    return items


def activity_summary(label: str) -> str:
    """Short spoken form: "Chethan Chowdry in #gold-cx"."""
    m = re.match(r"(?:New (?:message|mention) from |Reply, )?(.+?)(?: mentioned you)? in (?:thread in )?([#@]?[^:]+?):", label)
    if not m:
        return label[:60]
    who, where = m.group(1), m.group(2).strip()
    return f"DM from {who}" if where.startswith("@") else f"{who} in {where if where.startswith('#') else '#' + where}"


def slack_activity(n: int | str = 1) -> str:
    """Activity item N → open it in Slack, save its text, and start a Claude session in the wealth repo
    with the slack-activity skill (finds the thread, links CX ↔ OGold, drafts replies; never sends).
    The text goes through a file: it's written by other people and must never reach a shell."""
    n = int(n)
    _activate("Slack")
    press_keys("cmd+shift+m")
    time.sleep(0.9)
    pid = int(subprocess.run(["pgrep", "-xn", "Slack"], capture_output=True, text=True).stdout.split()[0])
    wid = _main_window(pid)
    items = _activity_items(pid, wid)
    if not 1 <= n <= len(items):
        raise RuntimeError(f"Activity has {len(items)} items, no number {n}")
    item = items[n - 1]
    ACT_DIR.mkdir(parents=True, exist_ok=True)
    (ACT_DIR / "item.json").write_text(json.dumps({"n": n, "label": item["label"],
                                                   "captured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}, indent=1))
    try:  # open it in Slack too, so the owner sees what Claude is working on
        _cua("click", {"pid": pid, "window_id": wid, "element_token": item["element_token"]})
    except Exception:
        pass
    cursor_claude(f"slack activity item {n} (details in ~/.jadoo/activity/item.json)")
    return f"activity {n}: {activity_summary(item['label'])}"


def cursor_claude(prompt: str, folder: str = str(CX_REPO)) -> str:
    """New terminal in Cursor, cd to the folder, start an interactive `claude` with the prompt."""
    proc = _activate("Cursor", need_window=True)
    _osascript(_NEW_TERMINAL_JS, "JavaScript", proc)
    time.sleep(1.5)  # the new terminal takes focus
    import shlex  # single-quoted: nothing in the prompt can be expanded by the shell ($, `, ")
    from models import model
    type_text(f"cd {shlex.quote(folder)} && claude --model {shlex.quote(model('session'))} "
              f"--allowedTools {shlex.quote(CX_TOOLS)} -- {shlex.quote(prompt)}", press_enter=True)
    return f"Cursor terminal: claude {prompt!r}"


def cx_issues(state: Path | None = None) -> list[dict]:
    """Issues from the Gold CX and PagerDuty state files (or one of them), each with its channel."""
    out = []
    for f in ([state] if state else (CX_STATE, PD_STATE, ACT_STATE)):
        try:
            d = json.loads(f.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        # an issue may carry its own channel (activity drafts span #gold-cx and the OGold channels)
        out += [dict(i, channel=i.get("channel") or d.get("channel", ""), _mtime=f.stat().st_mtime) for i in d.get("issues", [])]
    return out


def latest_cx_draft() -> dict | None:
    """The most recently drafted Gold CX issue (for "open the draft")."""
    drafted = [i for i in cx_issues() if i.get("status") == "drafted" or i.get("draft")]
    return max(drafted, key=lambda i: i["_mtime"]) if drafted else None  # newest file = latest draft


def find_cx_issue(spoken: str) -> dict | None:
    """'666' or '12666' -> the one issue whose Jira number ends with those digits."""
    digits = re.sub(r"\D", "", spoken)
    if len(digits) < 2:
        return None
    hits = [i for i in cx_issues() if re.sub(r"\D", "", i["jira"]).endswith(digits)]
    return hits[0] if len(hits) == 1 else None


def cx_issue(issue: str) -> str:
    """Open the issue's #gold-cx thread, click into its reply box and, if empty, type the saved draft."""
    import contacts
    i = latest_cx_draft() if issue in ("", "latest", "draft") else find_cx_issue(issue)
    if not i:
        raise RuntimeError(f"no unique Gold CX issue matching {issue!r} (say 'Jadoo, Gold CX' first)")
    team = contacts.load().get("slack_team", "")
    channel = i["channel"]  # written by the private gold-cx / pagerduty skill
    subprocess.run(["open", f"slack://channel?team={team}&id={channel}&message={i['ts']}&thread_ts={i['ts']}"],
                   check=True, timeout=20)
    _activate("Slack")
    time.sleep(1.5)
    pid = int(_osascript('tell application "System Events" to get unix id of process "Slack"'))
    wid = _main_window(pid)
    state = _cua("get_window_state", {"pid": pid, "window_id": wid, "session": "jadoo-cx",
                                      "query": "Reply to thread", "include_screenshot": False})
    row = next((l for l in state.get("tree_markdown", "").splitlines()
                if "AXTextArea" in l and "Reply to thread" in l), "")
    m = re.search(r"\[(\d+)\]", row)
    if not m:
        raise RuntimeError("thread reply box not found")
    _cua("click", {"pid": pid, "window_id": wid, "element_token": f"{state['snapshot_id']}:{m.group(1)}",
                   "session": "jadoo-cx"})
    existing = re.search(r'= "(.*)"', row)
    if i.get("draft") and not (existing and existing.group(1).strip()):
        type_text(i["draft"])
        return f"{i['jira']}: opened thread, typed the saved draft (say 'send' or what to change)"
    return f"{i['jira']}: opened thread" + (" (Slack draft already there)" if existing else "")


def gold_cx() -> str:
    return "gold cx started"  # the brain runs it in the background


def restart_self() -> str:
    """Restart Jadoo (app + brain) from a detached shell that outlives this process. The brain's
    own pattern is written as brain/server[.]py so pgrep never matches the shell running it."""
    app = REPO / "jadoo" / "build" / "Jadoo.app"
    script = (f"sleep 1.5; pkill -x Jadoo; sleep 2; pgrep -f 'jadoo/brain/server[.]py' | xargs kill 2>/dev/null; "
              f"sleep 1; open '{app}'")
    subprocess.Popen(["/bin/sh", "-c", script], start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return "restarting"


STANDUP_LABEL = "dev.hypermax.standup"
STANDUP_PLIST = Path.home() / "Library" / "LaunchAgents" / f"{STANDUP_LABEL}.plist"
STANDUP_SCRIPT = REPO / "jadoo" / "bin" / "standup-to-slack"


def schedule_standup(time_: str = "11:45", off: bool = False) -> str:
    """Daily standup to the owner's own Slack DM as a macOS LaunchAgent: runs even when Jadoo isn't,
    and a run missed while the Mac slept happens as soon as it wakes (launchd catches up)."""
    uid = str(os.getuid())
    subprocess.run(["launchctl", "bootout", f"gui/{uid}/{STANDUP_LABEL}"], capture_output=True)
    if off:
        STANDUP_PLIST.unlink(missing_ok=True)
        return "daily standup routine removed"
    m = re.fullmatch(r"(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?", time_.strip().lower().replace(" ", ""))
    if not m:
        raise RuntimeError(f"can't read the time {time_!r}")
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    h = h + 12 if m.group(3) == "pm" and h < 12 else (0 if m.group(3) == "am" and h == 12 else h)
    import plistlib
    STANDUP_PLIST.parent.mkdir(parents=True, exist_ok=True)
    STANDUP_PLIST.write_bytes(plistlib.dumps({
        "Label": STANDUP_LABEL, "ProgramArguments": [str(STANDUP_SCRIPT)],
        "StartCalendarInterval": {"Hour": h, "Minute": mi},
        "EnvironmentVariables": {"PATH": f"{Path.home()}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
        "StandardOutPath": str(Path.home() / ".jadoo" / "standup.log"),
        "StandardErrorPath": str(Path.home() / ".jadoo" / "standup.log"),
    }))
    subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(STANDUP_PLIST)], check=True, capture_output=True)
    return f"standup goes to your Slack DM every day at {h:02d}:{mi:02d}"


def standup_now() -> str:
    """Send today's standup to the owner's own DM now (again, if it was already sent)."""
    subprocess.Popen([str(STANDUP_SCRIPT), "--force"], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return "standup started; it lands in your Slack DM in a few minutes"


def dismiss_tasks() -> str:
    return "cleared the task list"  # the brain does it


def island_position(where: str = "top") -> str:
    return f"island at the {'bottom' if str(where).lower().startswith('b') else 'top'}"


def listen_mode(on: bool | str = True, **_: object) -> str:
    return "always listening" if str(on).lower() in ("true", "1", "on") else "wake word only"  # the brain flips it


def in_call() -> bool:
    """A meeting is on (Zoom's in-call helper, FaceTime, or a Meet/Teams/huddle window in front):
    the owner is talking to people, never to Jadoo, so ambient listening pauses."""
    if subprocess.run(["pgrep", "-xq", "CptHost"]).returncode == 0:  # Zoom runs it only during a call
        return True
    try:
        title = _osascript('''tell application "System Events"
            set p to first process whose frontmost is true
            set t to ""
            try
                set t to name of front window of p
            end try
            return (name of p) & "|" & t
        end tell''')
    except Exception:
        return False
    return bool(re.search(r"^FaceTime\||\bMeet - |\bHuddle\b|Zoom Meeting|\| Microsoft Teams.*(Meeting|Call)", title))


def pagerduty() -> str:
    return "pagerduty started"  # the brain runs it in the background


def tasks_status() -> str:
    return "tasks"  # answered by the brain (it owns the task list)


def cancel_task(id: str = "") -> str:  # noqa: A002 - matches the plan's field name
    return f"cancel {id}"


def agent_task(task: str = "") -> str:
    return "agent started"  # the brain starts the agent itself (it runs in the background)


ACTIONS = {
    "open_app": open_app, "quit_app": quit_app, "hide_app": hide_app,
    "move_window": move_window, "window_size": window_size, "menu_click": menu_click,
    "press_keys": press_keys, "type_text": type_text, "start_typing": start_typing,
    "open_url": open_url, "say": say, "slack_message": slack_message, "agent_task": agent_task,
    "media": media, "cursor_claude": cursor_claude, "cx_issue": cx_issue, "gold_cx": gold_cx, "pagerduty": pagerduty, "slack_mention": slack_mention, "slack_do": slack_do, "slack_activity": slack_activity, "schedule_standup": schedule_standup, "standup_now": standup_now, "dismiss_tasks": dismiss_tasks, "island_position": island_position, "clipboard_history": clipboard_history, "clipboard_paste": clipboard_paste, "beekeeper_connect": beekeeper_connect, "beekeeper_query": beekeeper_query, "polish_text": polish_text, "listen_mode": listen_mode,
    "tasks_status": tasks_status, "cancel_task": cancel_task,
}


def run_action(action: dict) -> str:
    name = action.get("action")
    if name not in ACTIONS:
        raise ValueError(f"unknown action {name!r}")
    args = {k: v for k, v in action.items() if k != "action" and v not in (None, "", [])}
    return ACTIONS[name](**args)


BROWSERS = {"Google Chrome", "Safari", "Arc", "Brave Browser", "Microsoft Edge"}


def screen_snapshot(max_chars: int = 1800) -> dict:
    """What is on screen right now, compactly: front app, window title, the browser tab (title +
    URL) and the main visible controls/text of the front window (cua-driver, ~0.1 s). Sent to
    Claude with every command that reaches it, so "this", "play it", "the second one" make sense.
    Never includes a screenshot."""
    snap: dict = {}
    try:
        info = _osascript('tell application "System Events" to tell (first process whose frontmost is true) '
                          'to get {name, unix id, name of front window}')
        name, pid, *title = [s.strip() for s in info.split(",")]
        snap.update(app=name, window_title=", ".join(title))
    except RuntimeError:
        return snap
    if name in BROWSERS or name == "Google Chrome":
        try:
            tab = _osascript(f'tell application "{name}" to get {{title, URL}} of active tab of front window')
            snap["browser_tab"] = tab
        except RuntimeError:
            pass
    cua = shutil.which("cua-driver") or str(Path.home() / ".local/bin/cua-driver")
    if Path(cua).exists():
        try:
            wins = json.loads(subprocess.run([cua, "call", "list_windows", json.dumps({"pid": int(pid)})],
                                             capture_output=True, text=True, timeout=3).stdout)["windows"]
            win = max(wins, key=lambda w: w["bounds"]["width"] * w["bounds"]["height"])
            state = json.loads(subprocess.run(
                [cua, "call", "get_window_state", json.dumps({"pid": int(pid), "window_id": win["window_id"],
                 "session": "jadoo-context", "include_screenshot": False, "max_elements": 200})],
                capture_output=True, text=True, timeout=4).stdout)
            tree = state.get("tree_markdown", "")
            tree = re.sub(r"\[\d+\] |\s*\[(?:actions|id)=[^\]]*\]\]?|\(menus collapsed[^)]*\)", "", tree)
            lines, in_menu = [], False
            for l in tree.splitlines():
                if "AXMenuBar" in l and not l.strip().startswith("- AXMenuBarItem"):
                    in_menu = True  # the menu bar says little about what is on screen
                    continue
                if in_menu and l.startswith("  "):
                    continue
                in_menu = False
                if l.strip() and not re.fullmatch(r"\s*- AX(Group|Button|Image)\s*", l):  # skip unlabeled noise
                    lines.append(l.rstrip())
            snap["visible"] = "\n".join(lines)[:max_chars]
        except Exception:
            pass
    return snap


_CTX_CACHE = {"at": 0.0, "value": {}}


def mac_context() -> dict:
    """Running apps, front app, displays, time. Reused for 4 s (it costs ~0.35 s per call)."""
    if time.time() - _CTX_CACHE["at"] < 4:
        return dict(_CTX_CACHE["value"], now=time.strftime("%A %d %B %Y, %H:%M %Z"))
    value = _mac_context()
    _CTX_CACHE.update(at=time.time(), value=value)
    return value


def _mac_context() -> dict:
    """What Claude needs to pick exact app names and targets."""
    js = """
    ObjC.import('AppKit'); ObjC.import('CoreGraphics');
    const se = Application('System Events');
    const apps = se.processes.whose({backgroundOnly: false})().map(p => { try { return p.displayedName(); } catch (e) { return null; } }).filter(Boolean);
    let front = ''; try { front = se.processes.whose({frontmost: true})[0].displayedName(); } catch (e) {}
    const s = $.NSScreen.screens; const screens = [];
    for (let i = 0; i < s.count; i++) { const x = s.objectAtIndex(i); const id = ObjC.unwrap(x.deviceDescription.objectForKey('NSScreenNumber'));
      screens.push((x.localizedName.js) + ($.CGDisplayIsBuiltin(id) ? ' (laptop)' : ' (monitor)')); }
    JSON.stringify({running_apps: apps, frontmost_app: front, displays: screens});"""
    now = time.strftime("%A %d %B %Y, %H:%M %Z")  # so "what time is it in Dubai" can be answered
    try:
        return dict(json.loads(_osascript(js, "JavaScript")), now=now)
    except Exception:
        return {"now": now}
