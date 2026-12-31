#!/usr/bin/env bash
set -euo pipefail

# Standalone CLI subset for a Mac without the full chezmoi setup.
# A managed Mac gets these tools from Brewfile instead.
upgrade=false
for arg in "$@"; do
  case "$arg" in
    --upgrade) upgrade=true ;;
    -h|--help)
      echo "Usage: bash $0 [--upgrade]"
      echo "Install missing commands. Only --upgrade updates existing Homebrew formulas."
      exit 0 ;;
    *) echo "Unknown argument: $arg (try --help)" >&2; exit 1 ;;
  esac
done

if [[ "$(uname -s)" != Darwin ]]; then
  echo "This installer requires macOS." >&2
  exit 1
fi

if ! command -v brew >/dev/null 2>&1; then
  echo "Homebrew required. See https://brew.sh" >&2
  exit 1
fi

# With a named formula, "brew outdated" exits non-zero precisely when it is old.
# Compare names in the full list and only act on the tools below.
outdated=""
if [[ "$upgrade" == true ]]; then
  brew update
  outdated=$(brew outdated --formula --quiet)
fi
installed=$(brew list --formula -1)

# Each entry is a command or command:formula when the names differ.
tools=(rg:ripgrep fd eza bat jq yq fzf delta:git-delta sd tree git gh glab just mise direnv)
failed=0
for item in "${tools[@]}"; do
  cmd=${item%%:*}
  formula=${item##*:}
  status=available
  if ! command -v "$cmd" >/dev/null 2>&1; then
    if ! brew install --formula "$formula"; then
      echo "$cmd: failed to install $formula" >&2
      failed=1
      continue
    fi
    status=installed
  elif ! grep -Fxq "$formula" <<<"$installed"; then
    status=external
  elif [[ "$upgrade" == true ]] && grep -Fxq "$formula" <<<"$outdated"; then
    if ! brew upgrade --formula "$formula"; then
      echo "$cmd: failed to upgrade $formula" >&2
      failed=1
      continue
    fi
    status=upgraded
  fi
  if version=$("$cmd" --version 2>&1); then
    printf '%-8s %-10s %s\n' "$cmd" "$status" "${version%%$'\n'*}"
  else
    echo "$cmd: version check failed" >&2
    failed=1
  fi
done

echo "Optional sign-in: gh auth login or glab auth login"
exit "$failed"
