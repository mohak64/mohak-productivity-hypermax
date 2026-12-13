#!/bin/bash

# Required parameters:
# @raycast.schemaVersion 1
# @raycast.title Window Full Screen
# @raycast.mode silent

# Optional parameters:
# @raycast.icon ⛶
# @raycast.packageName Window Tools
# @raycast.description Puts the front window into macOS full screen (hides the Dock and menu bar).

"$(dirname "$0")/lib/window-tools.sh" size full
