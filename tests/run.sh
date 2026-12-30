#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

# The tests create and push to disposable repositories.
git_vars=$(git rev-parse --local-env-vars)
for var in $git_vars; do unset "$var"; done

bash tests/backup-mac.sh
bash tests/gitleaks-hooks.sh
bash tests/dotfiles-doctor.sh
python3 -B -m unittest discover -s tests -v
