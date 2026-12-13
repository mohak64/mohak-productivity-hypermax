#!/bin/bash
# Thin wrapper so the Raycast scripts can call the JXA helper: window-tools.sh <args...>
osascript -l JavaScript "$(cd "$(dirname "$0")" && pwd)/window-tools.js" "$@"
