#!/usr/bin/env bash
set -euo pipefail

MONO_PY="$HOME/.config/mono-theme/mono.py"
if [[ ! -f "$MONO_PY" ]]; then
  exit 0
fi

# A login shell can put Apple's Python 3.9 first in PATH.
python="$(brew --prefix)/bin/python3"
if ! "$python" -c 'import tomllib' >/dev/null 2>&1; then
  echo "mono-theme: Python >= 3.11 with tomllib is required (brew install python)." >&2
  exit 1
fi

if ! "$python" "$MONO_PY" --skip-vault --check >/dev/null 2>&1; then
  "$python" "$MONO_PY" --skip-vault
fi
