# dotfiles

Публичные dotfiles для macOS и Linux VPS, управляемые через [chezmoi](https://www.chezmoi.io/).

В этом репозитории живут настройки окружения и команды установки. У [Neovim](https://github.com/Villhard/nvim) и [Mono](https://github.com/Villhard/mono-theme) отдельные публичные репозитории. Личные скиллы и заметки хранятся в двух приватных репозиториях.

| Профиль | Что устанавливается |
|---|---|
| Публичный Mac | Конфиги, Homebrew, Neovim и Mono. Без личных репозиториев и расписания бэкапа |
| Личный Mac | Всё из публичного профиля, `agent-harness`, расписание бэкапа и однократное клонирование `notes` |
| Linux VPS | Общие конфиги, Neovim и Mono. Скрипт установки также подключает `agent-harness`. Заметки и программы для Mac пропускаются |

## Быстрый старт на новом Mac

Установи [Homebrew](https://brew.sh/) и добавь его в `PATH`. Для личного профиля сначала восстанови доступ к GitHub по SSH из Bitwarden или Time Machine. Если для этого нужен `bw`, заранее выполни `brew install bitwarden-cli`. Проверь доступ командой `git ls-remote git@github.com:Villhard/agent-harness.git HEAD` и аналогично для `Villhard/notes.git`.

```bash
# 1. Остальные программы поставит Brewfile при первом применении
brew install chezmoi

# 2. Выбрать personal только при наличии доступа к обоим приватным репозиториям
chezmoi init --apply Villhard/dotfiles
(cd "$HOME" && mise install)

# 3. Продолжить в новой оболочке
exec zsh -l
```

При запросе Homebrew проверь полное имя стороннего пакета по [Brewfile](Brewfile). [Доверие к формуле](https://docs.brew.sh/Taps) можно ограничить одним пакетом. При ошибке установки устрани причину и повтори `chezmoi apply`.

Для Mac, на котором нужны только утилиты командной строки, есть [отдельный установщик](scripts/executable_setup-agent-cli.sh). Он устанавливает недостающие команды. Флаг `--upgrade` разрешает обновить формулы из его списка. При обычной установке через chezmoi этот скрипт не нужен.

Для Neon в T3 нужен [Antigravity CLI](https://antigravity.google/docs/getting-started/?app=antigravity&tab=cli). В новой оболочке запусти установку. Скрипт сохраняет только исполняемый файл `agy`, чтобы установщик не менял настройки оболочки и алиасы. На VPS этот шаг выполняется автоматически.

```bash
bash "$(chezmoi source-path)/scripts/install-agy.sh"
agy login
```

Пакет `codex` ставит CLI. Для работы в отдельном приложении Codex установи его отдельно. Войди в нужные аккаунты и проверь раскладку, Caps Lock и разрешения macOS для приложений.

Brewfile ставит через `uv` команды `colab` и `poetry`. Проверь `colab --help` и `poetry config virtualenvs.in-project` в новой оболочке. Ожидается `true`, чтобы Poetry создавал `.venv` в каталоге проекта. На Mac с уже установленными инструментами `--no-upgrade` сохраняет их версии. В Colab войди заново. Каталог моделей для `colab-llm` восстанавливается отдельно из бэкапа.

В личном профиле продолжи по разделу "Восстановление на новом Mac" в `~/Documents/notes/areas/tech/dotfiles-and-backup.md`. Если путь уже был занят, открой [приватную инструкцию восстановления](https://github.com/Villhard/notes/blob/master/areas/tech/dotfiles-and-backup.md). Там описаны вход в Bitwarden, подключение существующего бэкапа и перенос данных. В обоих профилях проверь результат командой `dotfiles-doctor`.

**Если SSH-ключ остался только в бэкапе**, начни с публичного профиля. В нём уже есть `bw`, `secrets-sync`, `rclone` и `restic`. Восстанови доступ к обоим приватным репозиториям. Затем открой `chezmoi edit-config`, поставь `personal = true` в разделе `[data]` и выполни `chezmoi apply`.

Обратное переключение на `personal = false` сохраняет ранее установленные файлы. Оно не отключает уже загруженный LaunchAgent. При обнаружении старого расписания `dotfiles-doctor` предупредит об этом без обращения к бэкапу.

### T3Cursor на личном Mac

При первом применении [скрипт установки](run_once_after_35-t3cursor.sh) собирает T3Cursor через `xcrun swiftc` и добавляет его в автозапуск. Утилита скрывает указатель при вводе текста в T3 Code. На новом Mac разреши `~/Applications/T3Cursor.app` мониторинг ввода в настройках конфиденциальности macOS. Выполни `t3cursor restart`, затем `t3cursor check`. Ожидаются три успешные проверки.

Если приложение или задание автозапуска уже существует, скрипт оставляет его на месте. После обновления исходников пересобери вручную командой `t3cursor build && t3cursor install`. Команда `t3cursor uninstall` удаляет приложение и задание автозапуска. Исходники и команда `t3cursor` остаются под управлением chezmoi.

### Ручные зависимости MCP

`Brewfile` не ставит MCP-серверы, на которые ссылаются агентские конфиги. После bootstrap поставь их вручную:

- **CuaDriver** - приложение `/Applications/CuaDriver.app` и симлинк `~/.local/bin/cua-driver` на `Contents/MacOS/cua-driver` (MCP-команда `cua-driver mcp`). В личном профиле проверь раздел "Локальный скилл CuaDriver" в `~/.config/skillshare/README.md`.
- **Dictator** — приложение `/Applications/Dictator.app` (MCP-helper `Contents/Helpers/dictator mcp`).
- **notes-search** нужен только на личном Mac. Установи `~/.local/share/notes-search` (`mcp-server.sh`, `cli.py`, `mcp_server.py`, `venv`, модели и индекс) по приватной инструкции `howto-local-notes-semantic-search`. Команду `~/.local/bin/search_notes` и подключение OpenCode создаёт chezmoi.

## Быстрый старт на Linux VPS (Ubuntu / Debian)

На Linux `chezmoi` автоматически пропускает macOS-специфику (`Brewfile`, `oh-my-zsh`, `p10k`, `Ghostty`, `notes`, `backup-mac`, macOS MCP) и применяет только общую базу (`git` с `gh` credential helper, `ripgrep`, `mise`, `Villhard/nvim`, `mono-theme`, `Villhard/agent-harness`, `t3`/`codex`/`opencode`).

Скрипт рассчитан на личный сервер с доступом к `agent-harness`. При сохранённом публичном профиле он остановится. Если хочешь подключить личные скиллы, открой `chezmoi edit-config`, проверь `personal = true` и `ci = false` в разделе `[data]` и повтори установку. Для публичного профиля используй сам chezmoi без `vps-setup.sh`.

Скрипт спрашивает у chezmoi, какой конфиг и репозиторий активны. Настройки Neovim, OpenCode и Skillshare устанавливаются в `~/.config`. Если `XDG_CONFIG_HOME` указывает на другую папку, сначала выбери, где хранить настройки приложений. Установщик не переносит существующие каталоги. Для данных можно задать отдельный `XDG_DATA_HOME`.

Если уже установлен OpenCode V1, сначала проверь [переход на V2](https://opencode.ai/docs/migrate-v1). Для [изоляции команд Codex](https://developers.openai.com/codex/concepts/sandboxing#prerequisites) скрипт ставит `bubblewrap` и запускает `codex sandbox -- /usr/bin/true`. Если ядро запрещает создавать пользовательские пространства имён, проверь ограничения сервера. Не отключай изоляцию ради установки.

Если провайдер выдал только `root`, сначала создай обычного пользователя с `sudo`.

```bash
apt-get update && apt-get install -y sudo curl ca-certificates
adduser dev && usermod -aG sudo dev
install -d -o dev -g dev -m 700 /home/dev/.ssh
test ! -e /home/dev/.ssh/authorized_keys && install -o dev -g dev -m 600 /root/.ssh/authorized_keys /home/dev/.ssh/authorized_keys
```

Проверь вход под новым пользователем во второй SSH-сессии до выхода из root. Остальные команды выполняй под этим пользователем (`ssh dev@vps`).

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

Для разовой команды с Mac используй `ssh dev@vps 'bash -lc "t3 service status"'`. Так Bash загрузит профиль с путями к CLI. При прямом запуске команды через SSH стандартный `.bashrc` Ubuntu и Debian может завершиться раньше, чем настроит `PATH`.

Если на VPS нужны API-ключи провайдеров (OpenRouter / SubQ / Refuseless), атомарно передай их с Mac в `~/.t3/service.env` без Bitwarden на сервере (сохраняет `T3CODE_LAN` и прочие настройки, выставляет `0600` и перезапускает сервис T3):

```bash
python3 "$(chezmoi source-path)/scripts/push-vps-keys.py" dev@vps
```

Скрипт передаёт только имеющиеся значения из разрешённого списка через stdin SSH. Отсутствие ключа на Mac оставляет старое значение на сервере. При ошибке перезапуска после записи ключи уже обновлены. Проверь `t3 service status` и `stat -c '%a %n' ~/.t3 ~/.t3/service.env` на VPS. Ожидаемые права - `700` и `600`.

## Обновление существующей машины

1. Проверь `chezmoi status --exclude=externals,scripts` и локальные правки в отдельных репозиториях. На Mac запусти `dotfiles-doctor`. Сначала сохрани нужные правки в источнике.
2. Для получения изменений из Git выполни `chezmoi update -R`. Команда обновит в том числе внешние репозитории, например Neovim и Mono. Для локальных изменений достаточно адресного применения из следующего раздела.
3. Проверь `chezmoi status --exclude=externals,scripts`. В личном профиле запусти `~/.config/skillshare/skills/writing-for-agents/scripts/sync-harness.sh --check`. На VPS также проверь `mise ls` и `t3 service status`.

**Заметки обновляются отдельно.** На личном Mac при первом применении [скрипт установки](run_once_before_15-notes.sh) клонирует `notes`, только если путь свободен. Существующую папку или ссылку он пропускает. `chezmoi update -R` не скачивает заметки. Хук Mono использует `--skip-vault`, поэтому CSS Obsidian и таблицы палитры остаются без изменений.

Чтобы получить заметки вручную, проверь `git -C "$HOME/Documents/notes" status -sb`. При чистом рабочем дереве выполни `git -C "$HOME/Documents/notes" pull --ff-only`. Если после переноса нужна новая копия в свободном каталоге, выполни `git clone git@github.com:Villhard/notes.git "$HOME/Documents/notes"`.

**Плагины Zsh на Mac.** В chezmoi 2.75.1 вложенные [внешние Git-репозитории](https://www.chezmoi.io/user-guide/include-files-from-elsewhere/) вызывают ошибку `inconsistent state`. Oh My Zsh остаётся в `~/.oh-my-zsh`. Для Powerlevel10k и fzf-tab [ZSH_CUSTOM](https://github.com/ohmyzsh/ohmyzsh/wiki/Customization) указывает на `~/.config/oh-my-zsh`. Пакет `zsh-autosuggestions` ставит Homebrew. Перед обновлением проверь свои дополнения в старом `~/.oh-my-zsh/custom`. Перенеси нужные отдельно. Старый каталог сохраняется.

На VPS `vps-setup.sh` обновляет собственный `~/.config/mise/conf.d/vps.toml`. Если под этим именем уже есть чужой файл, скрипт остановится. Перенеси местные настройки в `local.toml`, сохранив его содержимое. После изменения списка инструментов запускай `mise install`.

Скрипт настраивает `.bashrc` и первый доступный профиль из `.bash_profile`, `.bash_login`, `.profile`. Он проверяет оба файла до записи. При повреждённых маркерах `dotfiles-vps` или ссылке на файл профиля сначала проверь исходный файл.

## Как изменить настройку

- Найди корень через `chezmoi source-path`, а источник конкретного файла через `chezmoi source-path <файл>`. Для обычного файла после просмотра изменений можно использовать `chezmoi re-add <файл>`. Для шаблона или `modify_` меняй только нужные поля в исходнике. Не копируй каталоги клиентов целиком.
- Проверь `chezmoi apply --dry-run --verbose <файл>` в своём терминале. Вывод может содержать личные данные. Выполни `chezmoi apply <файл>`, затем `chezmoi verify <файл>`. Повторный предварительный просмотр должен быть пустым.
- При установке или удалении переносимого пакета обнови [Brewfile](Brewfile). Проверь `brew bundle check --file="$(chezmoi source-path)/Brewfile" --no-upgrade`.

### Настройки macOS

В новых сессиях Zsh редактор по умолчанию — `nvim`. Явно заданный `EDITOR` сохраняется. Общий файл `~/.config/git/ignore` исключает `.DS_Store` в любом каталоге.

[Список настроек](scripts/macos-settings.sh) используют и chezmoi, и `dotfiles-doctor`. Он охватывает клавиатуру, Dock и Finder, включая расширения файлов и строку пути. Хук `40-macos-defaults.sh` применяет изменения при обновлении списка. Если Finder ещё показывает старые значения, дождись окончания копирования файлов и перезапусти Finder. После ручной правки или обновления macOS вернуть настройки можно командой `bash "$(chezmoi source-path)/scripts/macos-settings.sh" --apply defaults`.

На личном Mac при каждом `chezmoi apply` хук `41-time-machine.sh` проверяет четыре кеша — `~/.cache/uv`, `~/.npm/_cacache`, `~/.bun/install/cache` и `~/go/pkg/mod`. Он добавляет в исключения Time Machine только существующие каталоги. После пересоздания кеша достаточно снова выполнить `chezmoi apply "$HOME/41-time-machine.sh"`. Расписание и содержимое старых копий остаются прежними. Команда `dotfiles-doctor` только проверяет настройки и исключения.

## Что ещё стоит перенести с Mac

Обычный `dotfiles-doctor` показывает число находок в строке `Setup review`. Это подсказки для разбора. Если у части папок нет доступа, `--review config` покажет доступные результаты и пропуски. Код завершения будет ненулевым.

```bash
dotfiles-doctor --review          # все предложения и принятые, но ещё не выполненные решения
dotfiles-doctor --review config   # один вид находок из brew, cask, app, config
dotfiles-doctor --decisions       # все сохранённые решения, включая скрытые
```

Для каждой находки скопируй ID из вывода. Примеры с условными именами работают только для найденных ID.

```bash
dotfiles-doctor --remember git brew:example
dotfiles-doctor --remember backup 'config:Library/Application Support/Example'
dotfiles-doctor --remember ignore config:.config/example
dotfiles-doctor --forget config:.config/example
```

`--remember` сохраняет выбор только на этом Mac в `~/.local/state/dotfiles-doctor/decisions.json` с правами `0600`. Можно указать несколько ID. `ignore` скрывает находку, `--forget` отменяет выбор. Для `git` и `backup` находка остаётся в `pending`, пока видна без выбранного источника. Команда ничего не устанавливает, не коммитит и не меняет состав бэкапа.

Чтобы сохранить исключения при смене Mac, перенеси этот файл напрямую в тот же путь до первого разбора находок. Права на каталог — `0700`, на файл — `0600`. Проверь `dotfiles-doctor --decisions`. В файле есть названия личных приложений, поэтому он остаётся вне Git и restic.

- `git` для пакета означает запись в Brewfile. Для приложения с ручной установкой сохрани инструкцию и после проверки выбери `ignore`. Бинарники и личные данные в Git не добавляй.
- `backup` применим только к `config:`. Проверь нужные файлы отдельно. `backup-mac paths` показывает исходные пути, включая обе базы SQLite, без подключения к restic. Исключения и правила копирования заданы в [backup-mac](private_dot_local/bin/executable_backup-mac).

Проверка сравнивает с Brewfile явно установленные формулы, cask и приложения верхнего уровня в `/Applications` и `~/Applications`. Для T3Cursor она проверяет наличие исходников и команды в chezmoi. Для настроек она смотрит на непустые каталоги в `~/.config` и на типичные имена файлов настроек в `~/Library/Application Support/<программа>`. Содержимое файлов не читается. Каталог с собственным Git или хотя бы одним путём в chezmoi либо бэкапе уже считается учтённым. Пустые каталоги и известные служебные файлы в `~/.config/colab-cli` пропускаются. Если там появится новый файл, проверка снова покажет папку.

## Что внутри

- **Shell:** `~/.zshenv`, `~/.zprofile`, `~/.zshrc`, `~/.p10k.zsh`
- **Git и CLI:** `~/.gitconfig`, `~/.config/git/ignore`, `ghostty`, `bat`, `eza`, `ripgrep`, `mise`, `gh/config.yml`, `cua-driver`
- **Агентские конфиги** включают `opencode.jsonc` и частичные шаблоны `modify_` для Codex (`config.toml`) и Antigravity/Gemini (`mcp_config.json`).
- **T3 Code.** Шаблон `settings.json` отключает резервную модель. На macOS также применяются `keybindings.json` и две настройки из `client-settings.json`. Чат скрывает успешные вызовы инструментов и открывается на последнем сообщении пользователя.
- **Skillshare** в личном профиле вне CI запускается через [хук chezmoi](run_after_30-skillshare-sync.sh.tmpl). Он вызывает тот же скрипт, что и при ручном обновлении. Если скиллы и правила совпадают, повторная синхронизация не запускается. При расхождениях скрипт обновляет файлы и сверяет копии. При конфликте сравни файлы вручную. Инструкция в `~/.config/skillshare/README.md`.
- **macOS и пакеты:** курированный `Brewfile` и `macos-defaults` (хуки `run_onchange_`)
- **Диагностика Mac** - `dotfiles-doctor` сверяет профиль, настройки, пакеты, тему, репозитории и Git-хуки. В личном профиле дополнительно проверяет секреты, доставку скиллов и правил, LaunchAgent и свежесть снимка текущего хоста.
- **Внешние репозитории** - `Villhard/nvim`, `Villhard/mono-theme`, на Mac также Oh My Zsh и плагины. В личном профиле добавляется `Villhard/agent-harness`.

## Секреты и бэкап на личном Mac

`secrets-sync` выгружает поля Hidden из Bitwarden в `~/.config/secrets/` с правами `0700` на каталог и `0600` на файлы. Пароль restic попадает только в `restic_password`. При удалении поля следующий запуск обновляет `env` и удаляет соответствующий файл по списку `.managed-keys.json`. Посторонние файлы он оставляет на месте.

| Команда | Что делает |
|---|---|
| `backup-mac paths` | Показывает список источников без доступа к репозиторию |
| `backup-mac snapshots` | Показывает доступные снимки |
| `backup-mac check` | Проверяет репозиторий с чтением 5% данных |
| `backup-mac postgres` | Сохраняет только выбранную базу и конфигурацию. Старые снимки остаются на месте |
| `backup-mac run` | Создаёт зашифрованный снимок и применяет правила хранения. Вызов без аргументов делает то же самое |

Перед отправкой скрипт создаёт временные копии SQLite для T3 и Handy через `VACUUM INTO` и проверяет каждую через `PRAGMA integrity_check`. Если одной базы нет или проверка не прошла, отправка не начинается. Для личного профиля установлен LaunchAgent. Расписание и восстановление описаны в личной заметке.

Из Dictator в снимок входит только `~/Library/Application Support/AgentHarness/dictation.json` с настройками диктовки и клавиш. Общий конфиг, рецепты и история остаются на старом Mac. Перед восстановлением закрой Dictator, сохрани текущий файл для отката и верни из проверенного снимка только `dictation.json` с правами `0600`. Разрешения macOS выдаются заново.

### PostgreSQL в OrbStack

Чтобы включить ежедневный бэкап одной базы, создай локальный файл `~/.local/state/backup-mac/postgres.json` с правами `0600` в каталоге `0700`. На другой Mac перенеси его отдельно. Пример для проекта в `~/svc/example` с сервисом Compose `database` и именованным томом `example_pg`:

```json
{
  "project": "example",
  "service": "database",
  "volume": "example_pg",
  "files": ["compose.yaml", "configure.py", "monitoring/config.yml"]
}
```

Сначала сохраняется снимок Mac с тегом `mac-backup`. Отдельный снимок `mac-postgres` содержит `<project>/database.dump` и только перечисленные файлы. Список проверь через `backup-mac paths`. Файл `.env`, старые дампы и тома мониторинга в него не входят. Скрипт убирает запасные пароли из подстановок Compose и проверяет конфиги через gitleaks. До включения проверь их на секреты вручную.

OrbStack должен работать, а контейнер базы должен существовать. Для работающей базы скрипт запускает `pg_dump` внутри контейнера. После штатной остановки он запускает копию базы в памяти без сети. При ошибке снимок Mac сохраняется, а предыдущие снимки базы остаются на месте. После устранения причины выполни `backup-mac postgres`. Команда `dotfiles-doctor` проверяет свежесть обоих снимков отдельно.

Для восстановления выбери ID с тегом `mac-postgres` в `backup-mac snapshots`. Подключи тот же репозиторий restic и выполни `restic restore "$ID" --verify --target "$EMPTY_DIR"` в пустой закрытый каталог. Восстанови дамп в новую пустую базу через `pg_restore --exit-on-error --single-transaction --no-owner --no-acl -d "$NEW_DB" "$EMPTY_DIR/example/database.dump"`. Роль владельца создай заранее. Перед запуском приложения верни `.env` отдельно и задай обязательные переменные Compose.

## Безопасность

- Значения секретов и ключей никогда не хранятся в этом репозитории.
- В `chezmoi` включено `add.secrets = "error"`.
- В трёх публичных репозиториях `pre-commit` проверяет подготовленные изменения через `gitleaks`. В Neovim и Mono хук берёт [общие правила](.gitleaks.toml) из `chezmoi source-path`, если в самом репозитории нет собственного конфига.
- Установщик пишет хуки только в каталог Git этого репозитория. При общей папке через [core.hooksPath](https://git-scm.com/docs/git-config) или симлинк проверь существующие хуки. Не меняй глобальную настройку ради одного проекта.
- На GitHub для `dotfiles`, `nvim` и `mono-theme` включены Secret scanning и Push protection.
- В `~/.config/nvim` после успешного `gitleaks` хук запускает `bash tests/run.sh`. Ошибка тестов блокирует коммит. Тесты проверяют рабочий каталог, включая незастейдженные изменения.

## Проверки перед push и CI

При изменении нескольких репозиториев сначала опубликуй зависимости, затем dotfiles. Для этого нужны Mono с флагом `--skip-vault` и личный `agent-harness` с командой `sync-harness.sh --check`.

В репозитории dotfiles хук `pre-push` запускает `bash tests/run.sh` один раз за push на Mac или VPS. При ошибке Git отменяет отправку. Если push только удаляет ветки или теги, хук пропускает тесты. Локально проверяется текущий рабочий каталог, включая незакоммиченные правки. Для ручного запуска из корня репозитория выполни `bash tests/run.sh`.

В GitHub Actions (`.github/workflows/ci.yml`) на каждый `push`, `pull_request` и `workflow_dispatch` запускается одна джоба `ci` на `ubuntu-latest` (с `concurrency`): сканирует всю историю git через `gitleaks` с `.gitleaks.toml`, прогоняет чистый `chezmoi init --apply` в CI-режиме, проверяет синтаксис `zsh`, идемпотентность повторного `chezmoi apply` и `bash tests/run.sh`. Версии `chezmoi` и `gitleaks` закреплены явно в workflow.
