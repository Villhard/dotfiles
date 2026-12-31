#!/usr/bin/env bash
set -euo pipefail

# Bootstrap a headless Ubuntu/Debian Linux VPS for background T3 Code + agents + Neovim.
# Run as a regular user with sudo (not root). Safe to re-run after an error.

write_managed_files() {
  python3 - "$@" <<'PY'
import hashlib
import os
from pathlib import Path
import sys
import tempfile

kind, content, *names = sys.argv[1:]
begin, end = "# >>> dotfiles-vps >>>", "# <<< dotfiles-vps <<<"
# The first release appended these snippets without markers. A single matching
# line can belong to a user function or conditional. Only migrate whole tails.
legacy = {
    ".profile": [
        'export PATH="$HOME/.local/bin:$HOME/.opencode/bin:$PATH"',
        'command -v mise >/dev/null 2>&1 && eval "$(mise activate bash --shims)"',
    ],
    ".bashrc": [
        'export RIPGREP_CONFIG_PATH="$HOME/.config/ripgrep/config"',
        'command -v mise >/dev/null 2>&1 && eval "$(mise activate bash)"',
        'command -v starship >/dev/null 2>&1 && eval "$(starship init bash)"',
    ],
}


def shell_profile(path, original):
    lines = original.splitlines()
    if (lines.count(begin) != lines.count(end) or lines.count(begin) > 1
            or (begin in lines and lines.index(begin) > lines.index(end))):
        raise SystemExit(f"Invalid dotfiles-vps markers in {path}; file left unchanged")
    if begin in lines:
        # Keep local overrides and return/exec statements on their original side.
        lines[lines.index(begin):lines.index(end) + 1] = [begin, content, end]
        return "\n".join(lines) + ("\n" if original.endswith("\n") else "")
    old = legacy.get(path.name)
    if old and lines[-len(old):] == old:
        del lines[-len(old):]
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines + ([""] if lines else []) + [begin, content, end, ""])


def mise_config(path, original):
    # fb34f21 shipped one unmarked vps.toml. Never take over an unrelated file.
    first_release = "f3d47e319fba184964e285626c2279ad0c8355d8ab814caac0d3ce74760ae38f"
    if (original and not original.startswith("# Managed by vps-setup.sh.")
            and hashlib.sha256(original.encode()).hexdigest() != first_release):
        raise SystemExit(f"Unmanaged {path}. Keep personal tools in local.toml before retrying.")
    return content + "\n"


# Validate both shell files before changing either one.
render = {"shell": shell_profile, "mise": mise_config}[kind]
changes = {}
for path in map(Path, names):
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise SystemExit(f"Refusing to replace non-regular profile or configuration file: {path}")
    original = path.read_text(encoding="utf-8") if path.exists() else ""
    updated = render(path, original)
    if updated != original:
        changes[path] = updated

for path, text in changes.items():
    tmp = tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False)
    try:
        with tmp:
            if path.exists():
                os.fchmod(tmp.fileno(), path.stat().st_mode & 0o777)
            tmp.write(text)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
PY
}

check_opencode() {
  # V1 and V2 share a command name. Don't apply V2 settings to an existing V1.
  type -P opencode >/dev/null || return 0
  local version
  version=$(opencode --version)
  if [[ "$version" =~ (^|[[:space:]])v?1\. ]]; then
    echo "Found OpenCode V1. Review https://opencode.ai/docs/migrate-v1 before applying the V2 config." >&2
    return 1
  fi
}

chezmoi_action() {
  local source config personal
  source=$(chezmoi source-path) || return 1
  config=$(chezmoi execute-template '{{ .chezmoi.configFile }}') || return 1
  if [[ "$source" != /* || "$config" != /* ]]; then
    echo "Could not determine the chezmoi source and config paths." >&2
    return 1
  fi
  if [[ -e "$source/.git" ]]; then
    case "$(git -C "$source" config --get remote.origin.url)" in
      https://github.com/Villhard/dotfiles|https://github.com/Villhard/dotfiles.git|git@github.com:Villhard/dotfiles.git) ;;
      *) echo "Unexpected origin in $source; leaving this checkout alone." >&2; return 1 ;;
    esac
  fi

  # promptBoolOnce keeps saved values even when init receives --promptBool.
  if [[ -f "$config" ]]; then
    personal=$(chezmoi execute-template '{{ and .personal (not .ci) }}') || return 1
    if [[ "$personal" != true ]]; then
      echo "VPS setup requires personal=true and ci=false. Profile left unchanged." >&2
      echo "For a personal VPS, review [data] with chezmoi edit-config, then run setup again." >&2
      return 1
    fi
  fi
  if [[ -e "$source/.git" && -f "$config" ]]; then echo update; else echo init; fi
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

  if [[ -n "${CI:-}" ]]; then
    echo "VPS setup requires a personal profile. CI disables private repositories." >&2
    return 1
  fi

  # Never install the invoking project's mise tools or update a different dotfiles repo.
  cd "$HOME"
  export PATH="$HOME/.local/bin:$HOME/.opencode/bin:$PATH"
  local action=""
  if command -v chezmoi >/dev/null 2>&1; then
    action=$(chezmoi_action)
  fi
  # The clients read XDG_CONFIG_HOME, but this repository installs them under ~/.config.
  local config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
  if [[ "${config_home%/}" != "$HOME/.config" && ! "$config_home" -ef "$HOME/.config" ]]; then
    echo "XDG_CONFIG_HOME differs from ~/.config. Skillshare and Neovim would miss their settings." >&2
    echo "Choose one configuration directory before installing. No files were moved." >&2
    return 1
  fi
  check_opencode

  echo "==> 1/7 Base apt packages"
  sudo env DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt-get update
  sudo env DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt-get install -y \
    ca-certificates git openssh-client curl jq tmux unzip build-essential python3-venv sqlite3 restic bubblewrap

  echo "==> 2/7 mise and declarative VPS CLI tools"
  if ! command -v mise >/dev/null 2>&1; then
    curl -fsSL https://mise.run | sh
  fi

  mkdir -p "$HOME/.config/mise/conf.d"
  local tools
  tools=$(cat <<'EOF'
# Managed by vps-setup.sh. Put personal extra tools in ~/.config/mise/conf.d/local.toml.
[tools]
neovim = "0.12"
starship = "latest"
lazygit = "latest"
tree-sitter = "latest"
ripgrep = "latest"
fd = "latest"
gh = "latest"
chezmoi = "2.75.1"
uv = "latest"
bun = "latest"
node = "latest"
python = "latest"
go = "latest"
gitleaks = "latest"
EOF
)
  write_managed_files mise "$tools" "$HOME/.config/mise/conf.d/vps.toml"

  mise install
  eval "$(mise activate bash --shims)"
  # A local mise profile can select a different binary.
  check_opencode

  # A restored config may predate the installation of chezmoi on this host.
  if [[ -z "$action" ]]; then action=$(chezmoi_action); fi

  # A login profile may source .bashrc or stand alone. Activate once in either case.
  local shell_block
  shell_block=$(cat <<'EOF'
for _d in "$HOME/.opencode/bin" "$HOME/.local/bin"; do
  case ":$PATH:" in *":$_d:"*) ;; *) export PATH="$_d:$PATH" ;; esac
done
unset _d
export RIPGREP_CONFIG_PATH="$HOME/.config/ripgrep/config"
if command -v mise >/dev/null 2>&1; then
  eval "$(mise activate bash --shims)"
fi
case $- in
  *i*)
    if [ -n "${BASH_VERSION:-}" ] && [ -z "${_dotfiles_vps_ready:-}" ]; then
      _dotfiles_vps_ready=1
      if command -v mise >/dev/null 2>&1; then eval "$(mise activate bash)"; fi
      if command -v starship >/dev/null 2>&1; then eval "$(starship init bash)"; fi
    fi
    ;;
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
  write_managed_files shell "$shell_block" "$HOME/.bashrc" "$login_profile"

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
    if [[ "$action" == update ]]; then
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
  if ! type -P agy >/dev/null; then
    bash "$(chezmoi source-path)/scripts/install-agy.sh"
  fi
  if ! command -v codex >/dev/null 2>&1; then
    curl -fsSL https://chatgpt.com/codex/install.sh | sh
  fi
  if ! command -v opencode >/dev/null 2>&1; then
    curl -fsSL https://opencode.ai/install | bash -s -- --no-modify-path
  fi
  local cli binary
  for cli in tailscale t3 agy codex opencode; do
    if ! binary=$(type -P "$cli") || [[ ! -f "$binary" || ! -x "$binary" ]]; then
      echo "Missing $cli in PATH or file not executable after installation." >&2
      return 1
    fi
  done
  if ! codex sandbox -- /usr/bin/true; then
    echo "Codex cannot run a sandboxed command. Check bubblewrap and user namespaces on this VPS." >&2
    return 1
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
       python3 "$(chezmoi source-path)/scripts/push-vps-keys.py" <user>@<vps>
EOF
}

if { exec 3</dev/tty; } 2>/dev/null; then
  main "$@" <&3 3<&-
else
  main "$@"
fi
