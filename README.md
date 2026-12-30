# dotfiles

Публичные macOS dotfiles, управляемые через [chezmoi](https://www.chezmoi.io/).

Часть связки из 3 публичных репозиториев вместе с [Villhard/nvim](https://github.com/Villhard/nvim) и [Villhard/mono-theme](https://github.com/Villhard/mono-theme).

## Быстрый старт на новом Mac

```bash
# 1. Поставить Homebrew и базовые инструменты
brew install chezmoi bitwarden-cli rclone restic python

# 2. Войти в Bitwarden
# Для personal = true сначала восстанови SSH-доступ к GitHub:
# chezmoi клонирует приватные agent-harness и notes по git@github.com.
bw login

# 3. Применить dotfiles (отвечать 'y' на вопрос про personal только при наличии SSH-доступа к приватным репо)
chezmoi init --apply Villhard/dotfiles

# 4. Перезапустить оболочку, чтобы новый PATH из ~/.zshenv подхватился в текущей сессии
exec zsh -l

# 5. Выгрузить API-ключи и RESTIC_PASSWORD из Bitwarden в ~/.config/secrets/ (0600)
secrets-sync

# 6. Авторизовать Яндекс.Диск для restic и проверить доступ к снапшотам
rclone config create yandex yandex
backup-mac snapshots

# 7. Проверить состояние системы
dotfiles-doctor
```

### Ручные зависимости MCP

`Brewfile` не ставит MCP-серверы, на которые ссылаются агентские конфиги. После bootstrap поставь их вручную:

- **CuaDriver** — приложение `/Applications/CuaDriver.app` и симлинк `~/.local/bin/cua-driver` на `Contents/MacOS/cua-driver` (MCP-команда `cua-driver mcp`).
- **Dictator** — приложение `/Applications/Dictator.app` (MCP-helper `Contents/Helpers/dictator mcp`).
- **notes-search** — `~/.local/share/notes-search` (`mcp-server.sh`, `cli.py`, `venv`, модели и индекс) и CLI `~/.local/bin/search_notes`; ставится отдельно по инструкции в приватных заметках.

## Что внутри

- **Shell:** `~/.zshenv`, `~/.zprofile`, `~/.zshrc`, `~/.p10k.zsh`
- **Git и CLI:** `~/.gitconfig`, `~/.config/git/ignore`, `ghostty`, `bat`, `eza`, `ripgrep`, `mise`, `gh/config.yml`, `cua-driver`
- **Агентские конфиги:** `opencode.jsonc`, `T3 Code` (`keybindings.json` + частичный `modify_` для `settings.json`), частичные `modify_` для `Codex` (`config.toml`) и `Antigravity/Gemini` (`mcp_config.json`), хук `skillshare sync` (при `personal = true`)
- **macOS и пакеты:** курированный `Brewfile` и `macos-defaults` (хуки `run_onchange_`)
- **Скрипты (`~/.local/bin/`):**
  - `secrets-sync` — выгружает hidden-поля из Bitwarden в `~/.config/secrets/` (`env` и отдельные файлы, `0600`; `RESTIC_PASSWORD` — только в `restic_password`, без экспорта в `env`)
  - `backup-mac` — зашифрованный офсайт-бэкап через `restic` + `rclone` (с безопасным снятием SQLite через `VACUUM INTO`)
  - `dotfiles-doctor` — единая проверка секретов, `chezmoi`, `Brewfile`, `mono-theme`, всех git-репозиториев и `restic`
- **Внешние репо:** `Villhard/nvim`, `Villhard/mono-theme`, Oh My Zsh и плагины (плюс опциональные приватные репо при `personal = true`)

## Безопасность

- Значения секретов и ключей никогда не хранятся в этом репозитории.
- В `chezmoi` включено `add.secrets = "error"`.
- Локальный `pre-commit` хук и GitHub Actions CI прогоняют `gitleaks` с кастомными правилами (`.gitleaks.toml`). В публичных репо (`dotfiles`, `nvim`, `mono-theme`) также включены нативные Secret scanning и Push protection GitHub.
- В `~/.config/nvim` после успешного `gitleaks` хук запускает `bash tests/run.sh`. Ошибка тестов блокирует коммит. Тесты проверяют рабочий каталог, включая незастейдженные изменения.

## Проверки перед push и CI

В `~/.local/share/chezmoi` хук `pre-push` запускает `bash tests/run.sh` один раз за push на реальном Mac. При ошибке Git отменяет отправку. Если push только удаляет ветки или теги, хук пропускает тесты. Локально проверяется текущий рабочий каталог, включая незакоммиченные правки; для ручного запуска из корня репозитория выполни `bash tests/run.sh`.

В GitHub Actions (`.github/workflows/ci.yml`) на каждый `push`, `pull_request` и `workflow_dispatch` запускается одна джоба `ci` на `ubuntu-latest` (с `concurrency`): сканирует всю историю git через `gitleaks` с `.gitleaks.toml`, прогоняет чистый `chezmoi init --apply` в CI-режиме, проверяет синтаксис `zsh`, идемпотентность повторного `chezmoi apply` и `bash tests/run.sh`. Версии `chezmoi` и `gitleaks` закреплены явно в workflow.
