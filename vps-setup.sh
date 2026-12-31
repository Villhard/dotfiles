#!/usr/bin/env bash
set -euo pipefail

# Bootstrap a headless Ubuntu/Debian Linux VPS for background T3 Code + agents + Neovim.
# Run as a regular user with sudo (not root). Safe to re-run after an error.

sync_managed_block() {
  local file="$1"
  local content="$2"
  local begin="# >>> dotfiles-vps >>>"
  local end="# <<< dotfiles-vps <<<"
  python3 - "$file" "$begin" "$end" "$content" <<'PY'
import os
import sys
import tempfile
from pathlib import Path

path = Path(sys.argv[1])
begin = sys.argv[2]
end = sys.argv[3]
content = sys.argv[4].rstrip("\n")

legacy_lines = {
    'export PATH="$HOME/.local/bin:$HOME/.opencode/bin:$PATH"',
    'command -v mise >/dev/null 2>&1 && eval "$(mise activate bash --shims)"',
    'export RIPGREP_CONFIG_PATH="$HOME/.config/ripgrep/config"',
    'command -v mise >/dev/null 2>&1 && eval "$(mise activate bash)"',
    'command -v starship >/dev/null 2>&1 && eval "$(starship init bash)"',
}

if path.is_symlink() or (path.exists() and not path.is_file()):
    raise SystemExit(f"Refusing to replace non-regular profile: {path}")
original = path.read_text(encoding="utf-8") if path.exists() else ""
lines = original.splitlines()
if (lines.count(begin) != lines.count(end) or lines.count(begin) > 1
        or (begin in lines and lines.index(begin) > lines.index(end))):
    raise SystemExit(f"Invalid dotfiles-vps markers in {path}; file left unchanged")
out = []
in_block = False
for line in lines:
    if line == begin:
        in_block = True
        continue
    if in_block:
        if line == end:
            in_block = False
        continue
    if line in legacy_lines:
        continue
    out.append(line)

while out and out[-1] == "":
    out.pop()

if out:
    out.append("")
out.append(begin)
out.extend(content.splitlines())
out.append(end)

new_text = "\n".join(out) + "\n"
if new_text == original:
    raise SystemExit(0)
fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.")
try:
    mode = os.stat(path).st_mode & 0o777 if path.exists() else 0o600
    os.fchmod(fd, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(new_text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp_name, path)
except Exception:
    try:
        os.unlink(tmp_name)
    except OSError:
        pass
    raise
PY
}

main() {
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

  # Never install the invoking project's mise tools or update a different dotfiles repo.
  cd "$HOME"
  local source="$HOME/.local/share/chezmoi"
  if [[ -e "$source/.git" ]]; then
    case "$(git -C "$source" config --get remote.origin.url)" in
      https://github.com/Villhard/dotfiles|https://github.com/Villhard/dotfiles.git|git@github.com:Villhard/dotfiles.git) ;;
      *) echo "Unexpected origin in $source; leaving this checkout alone." >&2; return 1 ;;
    esac
  fi

  echo "==> 1/7 Base apt packages"
  sudo env DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt-get update
  sudo env DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt-get install -y \
    ca-certificates git openssh-client curl jq tmux unzip build-essential python3-venv sqlite3 restic

  echo "==> 2/7 mise and declarative VPS CLI tools"
  export PATH="$HOME/.local/bin:$HOME/.opencode/bin:$PATH"
  if ! command -v mise >/dev/null 2>&1; then
    curl -fsSL https://mise.run | sh
  fi

  mkdir -p "$HOME/.config/mise/conf.d"
  local tools="$HOME/.config/mise/conf.d/vps.toml"
  if [[ -L "$tools" || ( -e "$tools" && ! -f "$tools" ) ]]; then
    echo "Refusing to replace non-regular file: $tools" >&2
    return 1
  fi
  cat > "$tools" <<'EOF'
# Managed by vps-setup.sh. Put personal extra tools in ~/.config/mise/conf.d/local.toml.
[tools]
neovim = "0.12"
starship = "latest"
lazygit = "latest"
tree-sitter = "latest"
ripgrep = "latest"
fd = "latest"
gh = "latest"
chezmoi = "2.75.0"
uv = "latest"
bun = "latest"
node = "latest"
python = "latest"
go = "latest"
gitleaks = "latest"
EOF

  mise install
  eval "$(mise activate bash --shims)"

  # Managed shell blocks:
  # - ~/.bashrc runs inside Ubuntu's ~/.profile BEFORE ~/.profile finishes, so PATH and
  #   mise shims must be set in ~/.bashrc before mise/starship activation.
  # - ~/.profile sets PATH, RIPGREP_CONFIG_PATH, and mise shims for non-interactive login
  #   shells (such as T3 Code fixPath) without clobbering interactive activation.
  bashrc_block=$(cat <<'EOF'
for _d in "$HOME/.opencode/bin" "$HOME/.local/bin"; do
  case ":$PATH:" in *":$_d:"*) ;; *) export PATH="$_d:$PATH" ;; esac
done
unset _d
export RIPGREP_CONFIG_PATH="$HOME/.config/ripgrep/config"
if command -v mise >/dev/null 2>&1; then
  eval "$(mise activate bash --shims)"
  eval "$(mise activate bash)"
fi
command -v starship >/dev/null 2>&1 && eval "$(starship init bash)"
EOF
)
  profile_block=$(cat <<'EOF'
for _d in "$HOME/.opencode/bin" "$HOME/.local/bin"; do
  case ":$PATH:" in *":$_d:"*) ;; *) export PATH="$_d:$PATH" ;; esac
done
unset _d
export RIPGREP_CONFIG_PATH="$HOME/.config/ripgrep/config"
case $- in
  *i*) ;;
  *) command -v mise >/dev/null 2>&1 && eval "$(mise activate bash --shims)" ;;
esac
EOF
)
  local login_profile="$HOME/.profile" override
  for override in "$HOME/.bash_profile" "$HOME/.bash_login"; do
    if [[ -f "$override" && -r "$override" ]]; then
      login_profile="$override"
      break
    fi
  done
  sync_managed_block "$HOME/.bashrc" "$bashrc_block"
  sync_managed_block "$login_profile" "$profile_block"

  echo "==> 3/7 skillshare (required before chezmoi apply)"
  if ! command -v skillshare >/dev/null 2>&1; then
    curl -fsSL https://raw.githubusercontent.com/runkids/skillshare/main/install.sh | sh
  fi

  echo "==> 4/7 GitHub authentication (HTTPS)"
  if ! gh auth status --hostname github.com >/dev/null 2>&1; then
    gh auth login --hostname github.com --git-protocol https --web --scopes workflow
  fi

  echo "==> 5/7 Apply Villhard/dotfiles via chezmoi"
  (
    export GIT_CONFIG_COUNT=1
    export GIT_CONFIG_KEY_0=credential.https://github.com.helper
    export GIT_CONFIG_VALUE_0='!gh auth git-credential'
    if [[ -d "$HOME/.local/share/chezmoi/.git" && -f "$HOME/.config/chezmoi/chezmoi.toml" ]]; then
      chezmoi update --apply -R
    else
      chezmoi init --apply \
        --promptBool 'Clone personal private repos (agent-harness, notes)=true' \
        Villhard/dotfiles
    fi
  )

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
  sudo loginctl enable-linger "$(id -un)"

  cat <<'EOF'

VPS bootstrap complete. Next steps:
  1. Reload login shell:      exec bash -l
  2. Connect Tailscale:       sudo tailscale up --ssh
  3. Start background T3:     t3 up
     (Optional OOM guard):    t3 service protect
  4. Authenticate agents:
       agy login --no-browser
       codex login --device-auth
       opencode auth login
  5. (Optional) Push API keys from Mac:
       python3 ~/.local/share/chezmoi/scripts/push-vps-keys.py <user>@<vps>
EOF
}

if { exec 3</dev/tty; } 2>/dev/null; then
  main "$@" <&3 3<&-
else
  main "$@"
fi
