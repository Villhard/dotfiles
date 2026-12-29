# dotfiles

Public macOS dotfiles managed by [chezmoi](https://www.chezmoi.io/).

Part of a 3-repo public setup alongside [Villhard/nvim](https://github.com/Villhard/nvim) and [Villhard/mono-theme](https://github.com/Villhard/mono-theme).

## Bootstrap on a new Mac

```bash
# 1. Install Homebrew and base tools
brew install chezmoi bitwarden-cli rclone restic

# 2. Apply dotfiles (answer 'y' to the personal prompt only if you have SSH access to private repos)
chezmoi init --apply Villhard/dotfiles

# 3. Sync API keys and RESTIC_PASSWORD from Bitwarden into ~/.config/secrets/ (0600)
bw login
secrets-sync

# 4. Verify everything
dotfiles-doctor
```

## Structure

- **Shell:** `~/.zshenv`, `~/.zprofile`, `~/.zshrc`, `~/.p10k.zsh`
- **Git & CLI:** `~/.gitconfig`, `~/.config/git/ignore`, `ghostty`, `bat`, `eza`, `ripgrep`, `mise`, `gh`, `cua-driver`
- **AI agents:** `opencode.jsonc`, `T3 Code` (`keybindings.json` + partial `modify_` for `settings.json`), partial `modify_` for `Codex` (`config.toml`) and `Antigravity/Gemini` (`mcp_config.json`), `skillshare` sync hook (when `personal = true`)
- **macOS & packages:** curated `Brewfile` + `macos-defaults.sh` (`run_onchange_` hooks)
- **Scripts (`~/.local/bin/`):**
  - `secrets-sync` — syncs hidden custom fields from Bitwarden into `~/.config/secrets/env` (`0600`)
  - `backup-mac` — encrypted offsite backup via `restic` + `rclone` (with safe SQLite `VACUUM INTO` staging)
  - `dotfiles-doctor` — single-command health check for secrets, chezmoi, Brewfile, mono-theme, git repos, and restic
- **External repos:** `Villhard/nvim`, `Villhard/mono-theme`, Oh My Zsh + plugins (plus optional private repos when `personal = true`)

## Security

- No secret values are ever stored in this repository.
- `chezmoi` enforces `add.secrets = "error"`.
- Local `pre-commit` hook and GitHub Actions CI run `gitleaks` with custom rules (`.gitleaks.toml`).
