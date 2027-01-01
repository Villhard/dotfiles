#!/usr/bin/env bash
set -euo pipefail

if [[ "$(uname -s)" != Darwin ]]; then
  echo "This installer requires macOS." >&2
  exit 1
fi

if [[ "$(uname -m)" != arm64 ]]; then
  echo "This installer requires Apple Silicon (arm64)." >&2
  exit 1
fi

apps_dir="${BB_APPS_DIR:-/Applications}"
app="$apps_dir/bb.app"
cli_rel="Contents/Resources/app.asar.unpacked/node_modules/bb-app/dist/bb.js"
cli_target="$app/$cli_rel"
bin="$HOME/.local/bin"
link="$bin/bb"

if [[ -d "$app" && -x "$cli_target" && -L "$link" && "$(readlink "$link")" == "$cli_target" ]]; then
  exit 0
fi

if [[ -e "$link" || -L "$link" ]]; then
  if [[ ! -L "$link" || "$(readlink "$link")" != "$cli_target" ]]; then
    echo "Refusing to overwrite $link. Check the existing path first." >&2
    exit 1
  fi
fi

if [[ ! -d "$app" ]]; then
  if [[ -e "$app" || -L "$app" ]]; then
    echo "Refusing to overwrite $app. Check the existing path first." >&2
    exit 1
  fi
  if [[ -n "${BB_VERSION:-}" ]]; then
    url="https://github.com/get-bb/bb/releases/download/desktop-v${BB_VERSION#v}/bb-${BB_VERSION#v}-arm64.zip"
  else
    url=$(curl -fsSL https://api.github.com/repos/get-bb/bb/releases/latest \
      | jq -r '.assets[] | select(.name | test("^bb-.*-arm64\\.zip$")) | .browser_download_url' \
      | head -n 1)
    if [[ -z "$url" ]]; then
      echo "Could not resolve latest bb arm64 zip release URL." >&2
      exit 1
    fi
  fi

  work=$(mktemp -d "${TMPDIR:-/tmp}/bb-install.XXXXXXXX")
  trap 'rm -rf -- "$work"' EXIT
  curl -fsSL -o "$work/bb.zip" "$url"
  ditto -x -k "$work/bb.zip" "$work/out"
  if [[ ! -d "$work/out/bb.app" || ! -x "$work/out/bb.app/$cli_rel" ]]; then
    echo "Downloaded archive did not contain bb.app with an executable CLI." >&2
    exit 1
  fi
  mkdir -p "$apps_dir"
  mv "$work/out/bb.app" "$app"
fi

if [[ ! -x "$cli_target" ]]; then
  echo "Expected executable CLI at $cli_target." >&2
  exit 1
fi

mkdir -p "$bin"
ln -s "$cli_target" "$link"
echo "Installed $app and $link"
