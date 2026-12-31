#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

# The tests create and push to disposable repositories.
git_vars=$(git rev-parse --local-env-vars)
for var in $git_vars; do unset "$var"; done

# Tests switch HOME. Resolve mise tools while its real configuration is still visible.
if [[ ":${PATH}:" == */mise/shims:* ]] && command -v mise >/dev/null 2>&1; then
  mise_bins="$(mise bin-paths | paste -sd: -)"
  if [[ -n "$mise_bins" ]]; then export PATH="$mise_bins:$PATH"; fi
fi

bash tests/backup-mac.sh
bash tests/gitleaks-hooks.sh
bash tests/dotfiles-doctor.sh
python3 -B -m unittest discover -s tests -v
