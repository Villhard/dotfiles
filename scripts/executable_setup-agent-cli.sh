#!/usr/bin/env bash
set -euo pipefail

# Basic CLI toolbelt for coding agents on macOS.
# Default: install missing tools only.
# Optional: pass --upgrade to upgrade only listed Homebrew formulas.
#
# Does not:
# - use sudo
# - use curl | sh
# - modify shell config
# - run gh/glab auth login
# - install tools outside the explicit list

UPGRADE=false

for arg in "$@"; do
  case "$arg" in
    --upgrade)
      UPGRADE=true
      ;;
    -h|--help)
      echo "Usage:"
      echo "  ./scripts/setup-agent-cli.sh"
      echo "  ./scripts/setup-agent-cli.sh --upgrade"
      exit 0
      ;;
    *)
      echo "Unknown argument: $arg"
      echo "Use --help for usage."
      exit 1
      ;;
  esac
done

if ! command -v brew >/dev/null 2>&1; then
  echo "Error: Homebrew is not installed."
  echo "Install Homebrew manually first: https://brew.sh"
  exit 1
fi

echo "Homebrew found:"
brew --version | head -n 1
echo

TOOLS=(
  "rg:ripgrep"
  "fd:fd"
  "eza:eza"
  "bat:bat"
  "jq:jq"
  "yq:yq"
  "fzf:fzf"
  "delta:git-delta"
  "sd:sd"
  "tree:tree"
  "git:git"
  "gh:gh"
  "glab:glab"
  "just:just"
  "mise:mise"
  "direnv:direnv"
)

already_installed=()
installed_now=()
updated_now=()
external_or_unmanaged=()
failed=()

echo "Updating Homebrew metadata..."
brew update
echo

is_brew_formula_installed() {
  local formula="$1"
  brew list --formula "$formula" >/dev/null 2>&1
}

is_brew_formula_outdated() {
  local formula="$1"
  brew outdated --formula "$formula" >/dev/null 2>&1
}

echo "Checking tools..."
echo

for item in "${TOOLS[@]}"; do
  cmd="${item%%:*}"
  formula="${item##*:}"

  echo "Tool: $cmd"
  echo "Formula: $formula"

  if command -v "$cmd" >/dev/null 2>&1; then
    echo "Status: command exists"
    already_installed+=("$cmd")

    if is_brew_formula_installed "$formula"; then
      echo "Source: Homebrew"

      if [ "$UPGRADE" = true ]; then
        if is_brew_formula_outdated "$formula"; then
          echo "Action: upgrading $formula"
          if brew upgrade "$formula"; then
            updated_now+=("$cmd")
          else
            echo "Failed to upgrade: $formula"
            failed+=("$formula")
          fi
        else
          echo "Action: already up to date"
        fi
      else
        echo "Action: skip upgrade"
      fi
    else
      echo "Source: not managed by Homebrew or formula name differs"
      echo "Action: not touching it"
      external_or_unmanaged+=("$cmd")
    fi
  else
    echo "Status: command missing"
    echo "Action: installing $formula"

    if brew install "$formula"; then
      installed_now+=("$cmd")
    else
      echo "Failed to install: $formula"
      failed+=("$formula")
    fi
  fi

  echo
done

echo
echo "Version check"
echo "============="

check_version() {
  local label="$1"
  local cmd="$2"

  echo
  echo "$label:"
  if ! eval "$cmd"; then
    echo "Version check failed: $cmd"
  fi
}

check_version "rg" "rg --version | head -n 1"
check_version "fd" "fd --version"
check_version "eza" "eza --version"
check_version "bat" "bat --version | head -n 1"
check_version "jq" "jq --version"
check_version "yq" "yq --version"
check_version "fzf" "fzf --version"
check_version "delta" "delta --version"
check_version "sd" "sd --version"
check_version "tree" "tree --version"
check_version "git" "git --version"
check_version "gh" "gh --version | head -n 1"
check_version "glab" "glab --version | head -n 1"
check_version "just" "just --version"
check_version "mise" "mise --version"
check_version "direnv" "direnv --version"

echo
echo "Summary"
echo "======="

echo
echo "Already available:"
if [ "${#already_installed[@]}" -eq 0 ]; then
  echo "  none"
else
  printf '  %s\n' "${already_installed[@]}"
fi

echo
echo "Installed now:"
if [ "${#installed_now[@]}" -eq 0 ]; then
  echo "  none"
else
  printf '  %s\n' "${installed_now[@]}"
fi

echo
echo "Updated now:"
if [ "${#updated_now[@]}" -eq 0 ]; then
  echo "  none"
else
  printf '  %s\n' "${updated_now[@]}"
fi

echo
echo "Available but not managed by Homebrew:"
if [ "${#external_or_unmanaged[@]}" -eq 0 ]; then
  echo "  none"
else
  printf '  %s\n' "${external_or_unmanaged[@]}"
fi

echo
echo "Failed:"
if [ "${#failed[@]}" -eq 0 ]; then
  echo "  none"
else
  printf '  %s\n' "${failed[@]}"
fi

echo
echo "Optional manual setup"
echo "====================="
echo
echo "GitHub auth:"
echo "  gh auth login"
echo
echo "GitLab auth:"
echo "  glab auth login"
echo
echo "direnv hook for zsh:"
echo '  echo '\''eval "$(direnv hook zsh)"'\'' >> ~/.zshrc'
echo
echo "mise activation for zsh:"
echo '  echo '\''eval "$(mise activate zsh)"'\'' >> ~/.zshrc'
echo
echo "fzf shell integration:"
echo '  $(brew --prefix)/opt/fzf/install'
echo

if [ "${#failed[@]}" -gt 0 ]; then
  exit 1
fi
