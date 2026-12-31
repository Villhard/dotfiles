#!/usr/bin/env bash
set -euo pipefail

# Cache folders may be created or replaced after the initial bootstrap.
[[ "$(uname -s)" == Darwin ]] || exit 0
exec bash "$CHEZMOI_SOURCE_DIR/scripts/macos-settings.sh" --apply caches
