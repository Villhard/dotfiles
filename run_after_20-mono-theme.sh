#!/usr/bin/env bash
set -euo pipefail

MONO_PY="$HOME/.config/mono-theme/mono.py"
if [[ -f "$MONO_PY" ]] && command -v python3 >/dev/null 2>&1; then
  if ! python3 "$MONO_PY" --check >/dev/null 2>&1; then
    python3 "$MONO_PY"
    if command -v bat >/dev/null 2>&1; then
      bat cache --build >/dev/null 2>&1 || true
    fi
  fi
fi
