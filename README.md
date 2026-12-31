# dotfiles

Публичные dotfiles для macOS и Linux VPS, управляемые через [chezmoi](https://www.chezmoi.io/).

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

## Быстрый старт на Linux VPS (Ubuntu / Debian)

На Linux `chezmoi` автоматически пропускает macOS-специфику (`Brewfile`, `oh-my-zsh`, `p10k`, `Ghostty`, `notes`, `backup-mac`, macOS MCP) и применяет только общую базу (`git` с `gh` credential helper, `ripgrep`, `mise`, `Villhard/nvim`, `mono-theme`, `Villhard/agent-harness`, `t3`/`codex`/`opencode`).

Если провайдер выдал только `root`, сначала создай обычного пользователя с `sudo`:

```bash
apt-get update && apt-get install -y sudo curl ca-certificates
adduser dev && usermod -aG sudo dev
mkdir -p /home/dev/.ssh && cp /root/.ssh/authorized_keys /home/dev/.ssh/
chown -R dev:dev /home/dev/.ssh && chmod 700 /home/dev/.ssh && chmod 600 /home/dev/.ssh/authorized_keys
```

Дальше под этим пользователем (`ssh dev@vps`):

```bash
# 1. Один скрипт ставит apt-базу, mise + dev CLI + neovim 0.12 + starship + lazygit,
#    skillshare, делает gh auth login (--scopes workflow), применяет dotfiles
#    и ставит Tailscale, T3 Code и CLI агентов
curl -fsSL https://raw.githubusercontent.com/Villhard/dotfiles/master/vps-setup.sh | bash

# 2. Перезапустить login shell, чтобы подхватились новые PATH и starship
exec bash -l

# 3. Подключить Tailscale и поднять фоновый T3 Code (T3 Connect / Tailscale)
sudo tailscale up --ssh
t3 up
# опционально защитить сервер T3 от OOM (сама команда запросит sudo):
t3 service protect

# 4. Авторизовать нужных агентов
agy login --no-browser
codex login --device-auth
opencode auth login
```

Если `gh` уже был авторизован без права на workflows, довыдай scope: `gh auth refresh -h github.com -s workflow`.

Если на VPS нужны API-ключи провайдеров (OpenRouter / SubQ / Refuseless), атомарно передай их с Mac в `~/.t3/service.env` без Bitwarden на сервере (сохраняет `T3CODE_LAN` и прочие настройки, выставляет `0600` и перезапускает сервис T3):

```bash
python3 ~/.local/share/chezmoi/scripts/push-vps-keys.py dev@vps
```

## Что внутри

- **Shell:** `~/.zshenv`, `~/.zprofile`, `~/.zshrc`, `~/.p10k.zsh`
- **Git и CLI:** `~/.gitconfig`, `~/.config/git/ignore`, `ghostty`, `bat`, `eza`, `ripgrep`, `mise`, `gh/config.yml`, `cua-driver`
- **Агентские конфиги** включают `opencode.jsonc` и частичные шаблоны `modify_` для Codex (`config.toml`) и Antigravity/Gemini (`mcp_config.json`).
- **T3 Code.** Шаблон `settings.json` отключает резервную модель. На macOS также применяются `keybindings.json` и две настройки из `client-settings.json`. Чат скрывает успешные вызовы инструментов и открывается на последнем сообщении пользователя.
- **Skillshare** при `personal = true` вне CI получает скиллы и общие правила в два шага. Их запускает [хук chezmoi](run_after_30-skillshare-sync.sh.tmpl). При ручном запуске из проекта укажи глобальную область явно. Для скиллов используй `skillshare sync -g`, для правил и справочников - `skillshare sync extras -g`. Предварительно добавь `--dry-run`, после проверь `skillshare diff -g --json`.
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
