#!/usr/bin/env bash
set -euo pipefail

# Bootstrap a headless Ubuntu/Debian Linux VPS for background T3 Code + agents + Neovim.
# Run as a regular user with sudo (not root). Safe to re-run after an error.

if [[ "$(uname -s)" != "Linux" ]]; then
  echo "vps-setup.sh is for Linux VPS only." >&2
  exit 1
fi

if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
  echo "Run as a regular user with sudo, not root. See README.md for initial user setup." >&2
  exit 1
fi

if ! command -v apt-get >/dev/null 2>&1; then
  echo "apt-get not found; this script supports Ubuntu/Debian." >&2
  exit 1
fi

append_line_once() {
  local file="$1"
  local line="$2"
  touch "$file"
  grep -qxF "$line" "$file" || printf '%s\n' "$line" >> "$file"
}

echo "==> 1/7 Base apt packages"
sudo apt-get update
sudo apt-get install -y \
  git curl jq tmux unzip build-essential python3-venv sqlite3 restic

echo "==> 2/7 mise and declarative VPS CLI tools"
export PATH="$HOME/.local/bin:$HOME/.opencode/bin:$PATH"
if ! command -v mise >/dev/null 2>&1; then
  curl -fsSL https://mise.run | sh
fi

mkdir -p "$HOME/.config/mise/conf.d"
cat > "$HOME/.config/mise/conf.d/vps.toml" <<'EOF'
[tools]
neovim = "0.12"
starship = "latest"
tree-sitter = "latest"
ripgrep = "latest"
fd = "latest"
gh = "latest"
chezmoi = "latest"
uv = "latest"
bun = "latest"
node = "latest"
python = "latest"
go = "latest"
gitleaks = "latest"
EOF

mise install
eval "$(mise activate bash --shims)"

# Login shell PATH (used by T3 Code fixPath) and interactive bash prompt/env.
append_line_once "$HOME/.profile" 'export PATH="$HOME/.local/bin:$HOME/.opencode/bin:$PATH"'
append_line_once "$HOME/.profile" 'command -v mise >/dev/null 2>&1 && eval "$(mise activate bash --shims)"'
append_line_once "$HOME/.bashrc" 'export RIPGREP_CONFIG_PATH="$HOME/.config/ripgrep/config"'
append_line_once "$HOME/.bashrc" 'command -v mise >/dev/null 2>&1 && eval "$(mise activate bash)"'
append_line_once "$HOME/.bashrc" 'command -v starship >/dev/null 2>&1 && eval "$(starship init bash)"'

echo "==> 3/7 skillshare (required before chezmoi apply)"
if ! command -v skillshare >/dev/null 2>&1; then
  curl -fsSL https://raw.githubusercontent.com/runkids/skillshare/main/install.sh | sh
fi

echo "==> 4/7 GitHub authentication (HTTPS)"
if ! gh auth status >/dev/null 2>&1; then
  gh auth login --hostname github.com --git-protocol https --web
fi

echo "==> 5/7 Apply Villhard/dotfiles via chezmoi"
GIT_CONFIG_COUNT=1 \
GIT_CONFIG_KEY_0=credential.https://github.com.helper \
GIT_CONFIG_VALUE_0='!gh auth git-credential' \
chezmoi init --apply \
  --promptBool 'Clone personal private repos (agent-harness, notes)=true' \
  Villhard/dotfiles

echo "==> 6/7 Tailscale, T3 Code, and coding agent CLIs"
if ! command -v tailscale >/dev/null 2>&1; then
  curl -fsSL https://tailscale.com/install.sh | sh
fi
if ! command -v t3 >/dev/null 2>&1; then
  curl -fsSL https://t3.codes/install.sh | sh
fi
if ! command -v agy >/dev/null 2>&1; then
  curl -fsSL https://antigravity.google/cli/install.sh | bash
fi
if ! command -v codex >/dev/null 2>&1; then
  curl -fsSL https://chatgpt.com/codex/install.sh | sh
fi
if ! command -v opencode >/dev/null 2>&1 && [[ ! -x "$HOME/.opencode/bin/opencode" ]]; then
  curl -fsSL https://opencode.ai/install | bash
fi

echo "==> 7/7 Enable systemd user lingering"
sudo loginctl enable-linger "$USER"

cat <<'EOF'

VPS bootstrap complete. Next steps:
  1. Connect Tailscale:       sudo tailscale up --ssh
  2. Start background T3:     t3 up   (and optional: sudo t3 service protect)
  3. Authenticate agents:     agy login --no-browser | codex login --device-auth | opencode auth login
  4. (Optional) Push API keys from Mac to ~/.t3/service.env (see README.md).
EOF
