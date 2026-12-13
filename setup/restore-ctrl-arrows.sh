#!/bin/bash
# Gives ⌃↑ / ⌃↓ back to Mission Control / App Exposé (undoes install-window-hotkeys.sh --free-ctrl-arrows).
# Remember to clear the ⌃↑ / ⌃↓ hotkeys in Raycast too, or the two will fight.
set -euo pipefail
w() { defaults write com.apple.symbolichotkeys AppleSymbolicHotKeys -dict-add "$1" \
  "<dict><key>enabled</key><true/><key>value</key><dict><key>parameters</key><array><integer>65535</integer><integer>$2</integer><integer>$3</integer></array><key>type</key><string>standard</string></dict></dict>"; }
w 32 126 8650752; w 34 126 8781824; w 33 125 8650752; w 35 125 8781824
/System/Library/PrivateFrameworks/SystemAdministration.framework/Resources/activateSettings -u
echo "Mission Control ⌃↑ and App Exposé ⌃↓ restored."
