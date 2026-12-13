#!/bin/bash
# Prepares this Mac for the Raycast window hotkeys in ../raycast-scripts.
#
#   ./setup/install-window-hotkeys.sh                 check prerequisites, make scripts executable, print Raycast steps
#   ./setup/install-window-hotkeys.sh --free-ctrl-arrows   also turn off macOS Mission Control / App Exposé on ⌃↑ / ⌃↓
#
# Safe to re-run. Raycast hotkeys themselves can only be set inside Raycast Settings (see the
# printed steps, or the window-hotkeys-setup skill which drives Raycast for you).
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPTS="$REPO/raycast-scripts"
ok()   { printf '  \033[32m✓\033[0m %s\n' "$1"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$1"; }

echo "Window hotkeys setup"

if [ "$(uname)" != "Darwin" ]; then echo "macOS only." >&2; exit 1; fi

if [ -d /Applications/Raycast.app ]; then ok "Raycast installed"
else
  warn "Raycast not installed"
  if command -v brew >/dev/null; then echo "    installing with Homebrew..."; brew install --cask raycast && ok "Raycast installed"
  else warn "install it from https://www.raycast.com and re-run"; exit 1; fi
fi

chmod +x "$SCRIPTS"/*.sh "$SCRIPTS"/lib/*.sh
ok "scripts executable"

if [ "${1:-}" = "--free-ctrl-arrows" ]; then
  # 32/34 = Mission Control (⌃↑, with and without fn), 33/35 = Application windows (⌃↓).
  w() { defaults write com.apple.symbolichotkeys AppleSymbolicHotKeys -dict-add "$1" \
    "<dict><key>enabled</key><false/><key>value</key><dict><key>parameters</key><array><integer>65535</integer><integer>$2</integer><integer>$3</integer></array><key>type</key><string>standard</string></dict></dict>"; }
  w 32 126 8650752; w 34 126 8781824; w 33 125 8650752; w 35 125 8781824
  /System/Library/PrivateFrameworks/SystemAdministration.framework/Resources/activateSettings -u
  ok "Mission Control / App Exposé no longer use ⌃↑ / ⌃↓ (undo: setup/restore-ctrl-arrows.sh)"
elif defaults read com.apple.symbolichotkeys AppleSymbolicHotKeys 2>/dev/null \
     | python3 -c 'import re,sys; t=sys.stdin.read(); m=re.search(r"\n\s*32 =\s*\{\s*enabled = 0;",t); sys.exit(0 if m else 1)'; then
  ok "⌃↑ / ⌃↓ already free (Mission Control shortcut off)"
else
  warn "⌃↑ / ⌃↓ still belong to Mission Control. Re-run with --free-ctrl-arrows to free them."
fi

cat <<STEPS

Now in Raycast (one time):
  1. Raycast Settings (⌘,) → Extensions → + → Add Script Directory → choose:
       $SCRIPTS
  2. Search "Window" and click "Record Hotkey" on each:
       Window Full Screen              ⌃↑
       Window Maximize (Dock visible)  ⌃↓
       Window to Monitor               ⌃⇧↑
       Window to Laptop                ⌃⇧↓
  3. The first time a hotkey runs, macOS may ask to let Raycast control "System Events": allow it.
     Raycast also needs Accessibility (System Settings → Privacy & Security → Accessibility).
STEPS
