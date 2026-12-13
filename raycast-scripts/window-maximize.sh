#!/bin/bash

# Required parameters:
# @raycast.schemaVersion 1
# @raycast.title Window Maximize (Dock visible)
# @raycast.mode silent

# Optional parameters:
# @raycast.icon 🔲
# @raycast.packageName Window Tools
# @raycast.description Maximizes the front window but stops above the Dock, leaving full screen if needed.

"$(dirname "$0")/lib/window-tools.sh" size dock
