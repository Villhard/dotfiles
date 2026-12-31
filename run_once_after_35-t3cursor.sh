#!/bin/sh
set -eu

# Bootstrap a new personal Mac. Leave an existing app, signing identity and login job alone.
[ "${CHEZMOI_COMMAND:-}" = apply ] || exit 0
for target in "$HOME/Applications/T3Cursor.app" "$HOME/Library/LaunchAgents/local.willhard.t3cursor.plist"; do
  if [ -e "$target" ] || [ -L "$target" ]; then
    exit 0
  fi
done
exec "$HOME/.local/bin/t3cursor" install
