#!/bin/sh
set -eu

# init --apply runs as "apply". Even the first update after migration must skip cloning.
[ "${CHEZMOI_COMMAND:-}" = apply ] || exit 0
vault="$HOME/Documents/notes"
if [ -e "$vault" ] || [ -L "$vault" ]; then
  exit 0
fi
prefix=git@github.com:
if [ "${DOTFILES_GITHUB_HTTPS:-}" = true ]; then prefix=https://github.com/; fi
git clone -- "${prefix}Villhard/notes.git" "$vault"
