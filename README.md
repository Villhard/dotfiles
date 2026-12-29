# dotfiles

Public macOS dotfiles managed by [chezmoi](https://www.chezmoi.io/).

## Bootstrap on a new Mac

```bash
# 1. Install Homebrew and chezmoi
brew install chezmoi

# 2. Apply dotfiles (answer 'y' to personal prompt only if you have SSH access to private repos)
chezmoi init --apply Villhard/dotfiles

# 3. Sync API keys from Bitwarden into ~/.config/secrets/env (0600)
bw login
secrets-sync
```

## Structure

- **Shell:** `~/.zshenv`, `~/.zprofile`, `~/.zshrc`, `~/.p10k.zsh`
- **Git & CLI:** `~/.gitconfig`, `~/.config/git/ignore`, `ghostty`, `bat`, `eza`, `ripgrep`, `mise`, `gh`, `cua-driver`
- **AI agents:** `opencode.jsonc`, `T3 Code` (`keybindings.json` + partial `modify_` for `settings.json`), partial `modify_` for `Codex` (`config.toml`) and `Antigravity/Gemini` (`mcp_config.json`), `skillshare` sync hook (when `personal = true`)
- **macOS & packages:** curated `Brewfile` + `macos-defaults.sh` (`run_onchange_` hooks)
- **Scripts:** `~/.local/bin/secrets-sync` and helper CLI tools
- **External repos:** `Villhard/nvim`, `Villhard/mono-theme`, Oh My Zsh + plugins (plus optional private repos when `personal = true`)
- **Secrets:** never stored in this repo; synced locally from Bitwarden via `secrets-sync`
