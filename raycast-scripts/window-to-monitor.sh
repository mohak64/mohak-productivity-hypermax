#!/bin/bash

# Required parameters:
# @raycast.schemaVersion 1
# @raycast.title Window to Monitor
# @raycast.mode silent

# Optional parameters:
# @raycast.icon ⬆️
# @raycast.packageName Window Tools
# @raycast.description Moves the front window to the monitor and maximizes it.

"$(dirname "$0")/lib/window-tools.sh" move monitor
