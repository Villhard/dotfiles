# dotfiles

Публичные dotfiles для macOS и Linux VPS, управляемые через [chezmoi](https://www.chezmoi.io/).

Часть связки из 3 публичных репозиториев вместе с [Villhard/nvim](https://github.com/Villhard/nvim) и [Villhard/mono-theme](https://github.com/Villhard/mono-theme).

## Быстрый старт на новом Mac

Установи [Homebrew](https://brew.sh/). Для личного профиля сначала восстанови доступ к GitHub по SSH из Bitwarden или Time Machine. Проверь чтение обоих приватных репозиториев командой `git ls-remote git@github.com:Villhard/agent-harness.git HEAD` и аналогично для `Villhard/notes.git`.

```bash
# 1. Поставить базовые инструменты
brew install chezmoi bitwarden-cli rclone restic python
command -v jq >/dev/null || brew install jq

# 2. Выбрать personal только при наличии доступа к обоим приватным репозиториям
chezmoi init --apply Villhard/dotfiles
(cd "$HOME" && mise install)

# 3. Продолжить в новой оболочке
exec zsh -l
```

T3 использует Neon по умолчанию. Установи [Antigravity CLI](https://antigravity.google/docs/getting-started/?app=antigravity&tab=cli) отдельно от Brewfile. Запусти T3, Codex и OpenCode, войди в нужные аккаунты. Проверь раскладку, назначение Caps Lock и разрешения macOS для приложений.

В публичном профиле достаточно `dotfiles-doctor`. В личном профиле подключи Bitwarden и существующий бэкап.

```bash
bw login
secrets-sync
# Только если подключение yandex ещё не настроено
rclone config create yandex yandex
backup-mac snapshots
dotfiles-doctor
```

Для переноса данных выбери снимок исходного Mac по имени хоста и времени. Введи его ID после `read`. Распакуй данные в отдельный пустой каталог.

```bash
export RESTIC_REPOSITORY="rclone:yandex:backups/mac-restic"
export RESTIC_PASSWORD_FILE="$HOME/.config/secrets/restic_password"
restic snapshots --tag mac-backup
read -r SNAPSHOT_ID
RESTORE_DIR="$(mktemp -d "$HOME/restic-restore.XXXXXXXX")"
restic restore "${SNAPSHOT_ID:?Укажи ID снимка}" --verify --target "${RESTORE_DIR:?}"
```

При ошибке остановись. В приватной заметке `dotfiles-and-backup` описаны перенос настроек и восстановление SQLite. Перед первым бэкапом на новом Mac открой T3 и Handy, чтобы появились обе базы. Проверка свежести требует снимка именно нового хоста.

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
install -d -o dev -g dev -m 700 /home/dev/.ssh
test ! -e /home/dev/.ssh/authorized_keys && install -o dev -g dev -m 600 /root/.ssh/authorized_keys /home/dev/.ssh/authorized_keys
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

Скрипт передаёт только имеющиеся значения из разрешённого списка через stdin SSH. Отсутствие ключа на Mac оставляет старое значение на сервере. При ошибке перезапуска после записи ключи уже обновлены, проверь `t3 service status`.

## Обновление существующей машины

1. Проверь `chezmoi status --exclude=externals,scripts` и локальные правки в отдельных репозиториях. На Mac запусти `dotfiles-doctor`. При расхождениях сначала сохрани нужные правки в источнике. Для обычного файла используй `chezmoi re-add <файл>`, для частично управляемого JSON или TOML правь шаблон `modify_`.
2. Запусти `chezmoi update -R`, чтобы подтянуть и внешние репозитории. Для применения собственных локальных правок достаточно `chezmoi apply`. Перед применением посмотри `chezmoi apply --dry-run --verbose` в своём терминале.
3. Проверь `chezmoi status --exclude=externals,scripts`. В личном профиле проверь `skillshare diff -g --json`. На VPS также проверь `mise ls` и `t3 service status`.

На VPS повторный запуск `vps-setup.sh` обновляет управляемый `vps.toml`, сохраняет `local.toml` и использует первый доступный профиль входа Bash. При повреждённых маркерах `dotfiles-vps` или ссылке на файл профиля скрипт останавливается. Сначала проверь исходный файл.

## Что внутри

- **Shell:** `~/.zshenv`, `~/.zprofile`, `~/.zshrc`, `~/.p10k.zsh`
- **Git и CLI:** `~/.gitconfig`, `~/.config/git/ignore`, `ghostty`, `bat`, `eza`, `ripgrep`, `mise`, `gh/config.yml`, `cua-driver`
- **Агентские конфиги** включают `opencode.jsonc` и частичные шаблоны `modify_` для Codex (`config.toml`) и Antigravity/Gemini (`mcp_config.json`).
- **T3 Code.** Шаблон `settings.json` отключает резервную модель. На macOS также применяются `keybindings.json` и две настройки из `client-settings.json`. Чат скрывает успешные вызовы инструментов и открывается на последнем сообщении пользователя.
- **Skillshare** при `personal = true` вне CI получает скиллы и общие правила в два шага. Их запускает [хук chezmoi](run_after_30-skillshare-sync.sh.tmpl). При ручном запуске из проекта укажи глобальную область явно. Для скиллов используй `skillshare sync -g`, для правил и справочников - `skillshare sync extras -g`. Предварительно добавь `--dry-run`, после проверь `skillshare diff -g --json`.
- **macOS и пакеты:** курированный `Brewfile` и `macos-defaults` (хуки `run_onchange_`)
- **Скрипты (`~/.local/bin/`):**
  - `secrets-sync` — выгружает hidden-поля из Bitwarden в `~/.config/secrets/` (`env` и отдельные файлы, `0600`; `RESTIC_PASSWORD` — только в `restic_password`, без экспорта в `env`)
  - `backup-mac` сохраняет зашифрованные копии через `restic` и `rclone`. Для SQLite используется `VACUUM INTO`. Из Ting берутся `config.json` и `micro/`, из Colab только `catalog.json`.
  - `dotfiles-doctor` сверяет профиль, `chezmoi`, `Brewfile`, тему, репозитории и Git-хуки. В личном профиле дополнительно проверяет секреты, доставку скиллов и правил, LaunchAgent и свежесть снимка.
- **Внешние репо:** `Villhard/nvim`, `Villhard/mono-theme`, Oh My Zsh и плагины (плюс опциональные приватные репо при `personal = true`)

## Безопасность

- Значения секретов и ключей никогда не хранятся в этом репозитории.
- В `chezmoi` включено `add.secrets = "error"`.
- Локальный `pre-commit` хук и GitHub Actions CI прогоняют `gitleaks` с кастомными правилами (`.gitleaks.toml`). В публичных репо (`dotfiles`, `nvim`, `mono-theme`) также включены нативные Secret scanning и Push protection GitHub.
- В `~/.config/nvim` после успешного `gitleaks` хук запускает `bash tests/run.sh`. Ошибка тестов блокирует коммит. Тесты проверяют рабочий каталог, включая незастейдженные изменения.

## Проверки перед push и CI

В `~/.local/share/chezmoi` хук `pre-push` запускает `bash tests/run.sh` один раз за push на реальном Mac. При ошибке Git отменяет отправку. Если push только удаляет ветки или теги, хук пропускает тесты. Локально проверяется текущий рабочий каталог, включая незакоммиченные правки; для ручного запуска из корня репозитория выполни `bash tests/run.sh`.

В GitHub Actions (`.github/workflows/ci.yml`) на каждый `push`, `pull_request` и `workflow_dispatch` запускается одна джоба `ci` на `ubuntu-latest` (с `concurrency`): сканирует всю историю git через `gitleaks` с `.gitleaks.toml`, прогоняет чистый `chezmoi init --apply` в CI-режиме, проверяет синтаксис `zsh`, идемпотентность повторного `chezmoi apply` и `bash tests/run.sh`. Версии `chezmoi` и `gitleaks` закреплены явно в workflow.
