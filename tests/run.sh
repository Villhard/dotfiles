#!/usr/bin/env bash
set -euo pipefail
unset CDPATH
cd "$(dirname "$0")/.."

# The tests create and push to disposable repositories.
git_vars=$(git rev-parse --local-env-vars)
for var in $git_vars; do unset "$var"; done

# Tests switch HOME. Resolve mise tools while its real configuration is still visible.
if [[ ":${PATH}:" == */mise/shims:* ]] && command -v mise >/dev/null 2>&1; then
  mise_bins="$(mise bin-paths | paste -sd: -)"
  if [[ -n "$mise_bins" ]]; then export PATH="$mise_bins:$PATH"; fi
fi

for file in dot_zshenv dot_zprofile private_dot_zshrc; do
  zsh -fn "$file"
done

# The suites are independent. Keep their homes and logs separate, and report
# every failure in a stable order even if another suite finishes first.
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
pids=()
names=()
start_suite() {
  local name=$1
  shift
  mkdir "$tmp/$name"
  env -i HOME="$tmp/$name" PATH="$PATH" LC_ALL=en_US.UTF-8 \
    GIT_ALLOW_PROTOCOL=file GIT_CONFIG_NOSYSTEM=1 GIT_TERMINAL_PROMPT=0 \
    "$@" </dev/null >"$tmp/$name.log" 2>&1 &
  pids+=("$!")
  names+=("$name")
}

start_suite backup bash tests/backup-mac.sh
start_suite hooks bash tests/gitleaks-hooks.sh
start_suite doctor bash tests/dotfiles-doctor.sh
start_suite python python3 -B -m unittest discover -s tests -v

failed=0
for i in "${!pids[@]}"; do
  name=${names[$i]}
  if ! wait "${pids[$i]}"; then
    echo "Failed: $name" >&2
    failed=1
  fi
  cat "$tmp/$name.log"
done
exit "$failed"
