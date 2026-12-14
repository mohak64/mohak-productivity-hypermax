#!/bin/bash
# Runs Jadoo's unit tests (no GUI, no ~/.jadoo changes). Run before every commit that touches jadoo/.
set -euo pipefail
R="$(cd "$(dirname "$0")/.." && pwd)"
PY="$R/jadoo/.venv/bin/python"; [ -x "$PY" ] || PY=python3
exec "$PY" -m unittest discover -s "$R/jadoo/tests" "$@"
