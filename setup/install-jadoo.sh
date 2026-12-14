#!/bin/bash
# Installs Jadoo, the "Hey Jadoo" voice assistant (see docs/jadoo.md). Safe to re-run.
#   ./setup/install-jadoo.sh            install / update and start at login
#   ./setup/install-jadoo.sh --remove   stop it and remove the login item (keeps ~/.jadoo)
set -euo pipefail
R="$(cd "$(dirname "$0")/.." && pwd)"; J="$R/jadoo"
LABEL="dev.hypermax.jadoo"; PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
ok()   { printf '  \033[32m✓\033[0m %s\n' "$1"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$1"; }

if [ "${1:-}" = "--remove" ]; then
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"; pkill -f "Jadoo.app/Contents/MacOS/Jadoo" 2>/dev/null || true
  ok "Jadoo stopped and removed from login items (your voiceprint in ~/.jadoo is kept)"; exit 0
fi

echo "Jadoo setup"
[ "$(uname)" = "Darwin" ] || { echo "macOS only" >&2; exit 1; }
command -v claude >/dev/null && ok "Claude Code CLI found ($(command -v claude))" \
  || { warn "Claude Code CLI ('claude') not found: install Claude Code and sign in first"; exit 1; }
xcrun --find swiftc >/dev/null 2>&1 && ok "Swift compiler found" || { warn "run: xcode-select --install"; exit 1; }

PY=""; for c in python3.13 python3.12 python3.11; do command -v $c >/dev/null && { PY=$(command -v $c); break; }; done
[ -n "$PY" ] || { warn "needs Python 3.11-3.13 (brew install python@3.13)"; exit 1; }
if [ ! -x "$J/.venv/bin/python" ]; then "$PY" -m venv "$J/.venv"; fi
"$J/.venv/bin/pip" install -q --upgrade pip
"$J/.venv/bin/pip" install -q -r "$J/requirements.txt"
ok "Python environment ready (voice model downloads on first start, ~80 MB)"
K="$HOME/.jadoo/models/kokoro"; mkdir -p "$K"
for f in kokoro-v1.0.onnx voices-v1.0.bin; do
  [ -s "$K/$f" ] || curl -fsSL -o "$K/$f" "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/$f"
done
ok "Jadoo's voice ready (Kokoro, local)"

"$R/setup/build-jadoo-listener.sh" >/dev/null && ok "Jadoo.app built"
chmod +x "$J/bin/jadoo"

mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<PLISTEOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>$J/build/Jadoo.app/Contents/MacOS/Jadoo</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>ProcessType</key><string>Interactive</string>
</dict></plist>
PLISTEOF
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
pkill -f "Jadoo.app/Contents/MacOS/Jadoo" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
ok "Jadoo starts at login and is running now (🎙 in the menu bar)"

cat <<STEPS

First run: macOS asks Jadoo for Microphone, Speech Recognition, Accessibility and permission to
control "System Events": allow all four. Dictation must be ON (System Settings > Keyboard > Dictation).
Then teach it your voice:   $J/bin/jadoo enroll     (and say any 10 sentences)
Remove:                     $R/setup/install-jadoo.sh --remove
STEPS
