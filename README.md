# dotfiles

Публичные macOS dotfiles, управляемые через [chezmoi](https://www.chezmoi.io/).

Часть связки из 3 публичных репозиториев вместе с [Villhard/nvim](https://github.com/Villhard/nvim) и [Villhard/mono-theme](https://github.com/Villhard/mono-theme).

## Быстрый старт на новом Mac

```bash
# 1. Поставить Homebrew и базовые инструменты
brew install chezmoi bitwarden-cli rclone restic

# 2. Применить dotfiles (отвечать 'y' на вопрос про personal только при наличии SSH-доступа к приватным репо)
chezmoi init --apply Villhard/dotfiles

# 3. Выгрузить API-ключи и RESTIC_PASSWORD из Bitwarden в ~/.config/secrets/ (0600)
bw login
secrets-sync

# 4. Проверить состояние системы
dotfiles-doctor
```

## Что внутри

- **Shell:** `~/.zshenv`, `~/.zprofile`, `~/.zshrc`, `~/.p10k.zsh`
- **Git и CLI:** `~/.gitconfig`, `~/.config/git/ignore`, `ghostty`, `bat`, `eza`, `ripgrep`, `mise`, `gh/config.yml`, `cua-driver`
- **Агентские конфиги:** `opencode.jsonc`, `T3 Code` (`keybindings.json` + частичный `modify_` для `settings.json`), частичные `modify_` для `Codex` (`config.toml`) и `Antigravity/Gemini` (`mcp_config.json`), хук `skillshare sync` (при `personal = true`)
- **macOS и пакеты:** курированный `Brewfile` и `macos-defaults` (хуки `run_onchange_`)
- **Скрипты (`~/.local/bin/`):**
  - `secrets-sync` — выгружает hidden-поля из Bitwarden в `~/.config/secrets/env` (`0600`)
  - `backup-mac` — зашифрованный офсайт-бэкап через `restic` + `rclone` (с безопасным снятием SQLite через `VACUUM INTO`)
  - `dotfiles-doctor` — единая проверка секретов, `chezmoi`, `Brewfile`, `mono-theme`, всех git-репозиториев и `restic`
- **Внешние репо:** `Villhard/nvim`, `Villhard/mono-theme`, Oh My Zsh и плагины (плюс опциональные приватные репо при `personal = true`)

## Безопасность

- Значения секретов и ключей никогда не хранятся в этом репозитории.
- В `chezmoi` включено `add.secrets = "error"`.
- Локальный `pre-commit` хук и GitHub Actions CI прогоняют `gitleaks` с кастомными правилами (`.gitleaks.toml`).
