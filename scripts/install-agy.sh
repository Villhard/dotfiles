#!/usr/bin/env bash
set -euo pipefail

if [[ "$(uname -s)" != Darwin ]]; then
  echo "This installer requires macOS." >&2
  exit 1
fi

bin="$HOME/.local/bin"
if existing=$(type -P agy) && [[ -f "$existing" && -x "$existing" ]]; then exit 0; fi
if [[ -f "$bin/agy" && -x "$bin/agy" ]]; then exit 0; fi
if [[ -e "$bin/agy" || -L "$bin/agy" ]]; then
  echo "Refusing to overwrite $bin/agy. Check the existing path first." >&2
  exit 1
fi

# Keep only the executable. The upstream installer edits shell profiles.
mkdir -p "$bin"
work=$(mktemp -d "$bin/.agy.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cd "$work"
curl -fsSL https://antigravity.google/cli/install.sh -o install.sh
HOME="$work" XDG_CONFIG_HOME="$work/.config" ZDOTDIR="$work" BASH_ENV='' bash install.sh >install.log 2>&1 || {
  cat install.log >&2
  exit 1
}
if [[ ! -f .local/bin/agy || ! -x .local/bin/agy || -L .local/bin/agy ]]; then
  echo "Antigravity installer did not produce an executable." >&2
  exit 1
fi
ln .local/bin/agy "$bin/"
echo "Installed $bin/agy"
