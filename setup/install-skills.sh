#!/bin/bash
# Links every skill in ../skills into ~/.claude/skills so Claude Code can use them.
# Symlinks, so `git pull` updates them. Safe to re-run; never overwrites a different skill.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}"
mkdir -p "$DEST"
for dir in "$REPO"/skills/*/; do
  name="$(basename "$dir")"; target="$DEST/$name"
  if [ -L "$target" ] && [ "$(readlink "$target")" = "${dir%/}" ]; then echo "  = $name (already linked)"
  elif [ -e "$target" ]; then echo "  ! $name skipped: $target already exists and is not this repo's skill"
  else ln -s "${dir%/}" "$target"; echo "  + $name"; fi
done
echo "Skills are in $DEST. Restart Claude Code to load new ones."
