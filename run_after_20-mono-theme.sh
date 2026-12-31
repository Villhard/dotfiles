#!/usr/bin/env bash
set -euo pipefail

MONO_PY="$HOME/.config/mono-theme/mono.py"
if [[ ! -f "$MONO_PY" ]]; then
  exit 0
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "mono-theme: python3 not found; install Python >= 3.11 (brew install python)." >&2
  exit 1
fi

if ! python3 -c 'import tomllib' >/dev/null 2>&1; then
  echo "mono-theme: Python >= 3.11 with tomllib is required (brew install python)." >&2
  exit 1
fi

if ! python3 "$MONO_PY" --skip-vault --check >/dev/null 2>&1; then
  python3 "$MONO_PY" --skip-vault
fi
