# Настройки macOS

Git хранит историю выбранных настроек. [chezmoi](https://www.chezmoi.io/) применяет их на Mac. [Neovim](https://github.com/Villhard/nvim) и [Mono](https://github.com/Villhard/mono-theme) можно использовать отдельно. Общие правила агентов и тексты живут в приватных репозиториях.

## Изменить одну настройку

Например, для Ghostty сначала проверь файл на Mac и его источник в Git.

```bash
file="$HOME/.config/ghostty/config"
repo="$(chezmoi source-path)"
chezmoi diff "$file"
git -C "$repo" status --short -- dot_config/ghostty/config
```

- **Изменил файл на Mac.** Если в источнике нет своих незавершённых правок, выполни `chezmoi re-add "$file"`. Проверь `git -C "$repo" diff -- dot_config/ghostty/config` и закоммить нужное.
- **Изменил источник.** Выполни `chezmoi apply "$file"`, затем `chezmoi verify "$file"`. Для первой установки в отсутствующий каталог добавь `--parent-dirs` к `apply`.
- **Файл создаётся из шаблона или через `modify_`.** Найди источник через `chezmoi source-path "$file"`. Меняй в нём только управляемые поля. Целый конфиг клиента может содержать локальные пути, историю и токены.

### Вернуть прошлую версию одного файла

Сначала сохрани незавершённые правки и проверь, что у выбранного файла нет расхождений на Mac и в Git. Найди нужную версию и подставь её хеш вместо `COMMIT`.

```bash
repo="$(chezmoi source-path)"
git -C "$repo" log --oneline -- dot_config/ghostty/config
git -C "$repo" restore --source=COMMIT --worktree -- dot_config/ghostty/config
chezmoi diff "$HOME/.config/ghostty/config"
chezmoi apply "$HOME/.config/ghostty/config"
chezmoi verify "$HOME/.config/ghostty/config"
```

Откат останется изменением в рабочем дереве. Его можно сохранить отдельным коммитом. Остальные файлы и установочные скрипты при адресном применении не затрагиваются.

## Где что лежит

| Настройка | Источник |
|---|---|
| Zsh, PATH, редактор и приглашение | [zshenv](dot_zshenv), [zprofile](dot_zprofile), [zshrc](private_dot_zshrc), [Powerlevel10k](dot_p10k.zsh) |
| Git, терминал и CLI | [gitconfig](dot_gitconfig.tmpl), [dot_config/](dot_config/) |
| Клавиатура, Dock, Finder | [macos-settings.sh](scripts/macos-settings.sh) |
| BB, T3 Code, Codex, Gemini, OpenCode | [BB](scripts/bb-settings.sh), [T3](private_dot_t3/private_userdata/), [Codex](dot_codex/), [Gemini](dot_gemini/config/), [OpenCode](dot_config/opencode/) |
| Программы и команды | [Brewfile](Brewfile), [локальные утилиты](private_dot_local/bin/) |

Для системных настроек выполни `bash "$(chezmoi source-path)/scripts/macos-settings.sh" --check`. Флаг `--apply` записывает только отличающиеся значения. Если Finder показывает прежние настройки, дождись окончания копирования файлов и перезапусти Finder.

`dotfiles-doctor` проверяет настройки Mac, пакеты, тему Mono без Obsidian и хуки Git. О незакоммиченных правках он предупреждает только в самих dotfiles. Неотправленные коммиты проверяет во всех подключённых репозиториях. В личном профиле он также проверяет права доступа к ключам и доставку правил агентам.

Поиск неучтённых программ и настроек запускается только по запросу через `dotfiles-doctor --review` или `dotfiles-doctor --review config`. Он читает имена файлов и папок. Решения `--remember git` и `--remember ignore` остаются локальными. Посмотреть их можно через `--decisions`, отменить через `--forget <ID>`.

## Быстрый старт на новом Mac

Для полной установки открой Terminal под обычным пользователем и вставь одну строку.

```bash
(setup=$(curl -fsSL https://raw.githubusercontent.com/Villhard/dotfiles/master/scripts/setup-mac.sh) && /bin/bash -c "$setup")
```

[Установщик](scripts/setup-mac.sh) подготовит Homebrew и chezmoi. Подтверди системные запросы и выбери профиль.

- **1. Личный Mac** добавляет Agent Harness, T3Cursor, `colab-llm` и заметки к публичному профилю. Нужен доступ к `Villhard/agent-harness` и `Villhard/notes`. Подойдёт SSH или вход в GitHub через браузер.
- **2. Публичный Mac** устанавливает настройки, программы из Brewfile, Neovim и Mono. Вход в GitHub не требуется.

Перед заменой отличающихся настроек Git и GitHub CLI установщик спросит подтверждение. Enter останавливает установку. Повторный запуск использует сохранённый профиль. После установки открой новую вкладку терминала и запусти `dotfiles-doctor`.

Чтобы сменить профиль, открой `chezmoi edit-config`, измени `personal` в разделе `[data]` и выполни `chezmoi apply`.

- `personal = true` подключает личные репозитории через настроенный SSH. Если сохранено `githubHTTPS = true`, используется HTTPS.
- `personal = false` сохраняет уже установленные личные файлы. При повторном запуске установщик игнорирует `githubHTTPS` и не запрашивает вход в GitHub.

### Что требует ручной настройки

- **Ключи.** После входа в Bitwarden запусти `secrets-sync`. Команда обновляет файлы в `~/.config/secrets/` с правами `0600` и убирает только ранее управляемые ключи. Для нового окружения перезапусти нужные процессы.
- **T3Cursor.** Утилита скрывает указатель при вводе в T3 Code. Разреши мониторинг ввода для `~/Applications/T3Cursor.app`, затем выполни `t3cursor restart` и `t3cursor check`. Для пересборки служит `t3cursor build && t3cursor install`, для удаления приложения и его автозапуска — `t3cursor uninstall`.
- **Агенты.** Для Neon запусти `bash "$(chezmoi source-path)/scripts/install-agy.sh"` и `agy login`, для BB — `bash "$(chezmoi source-path)/scripts/install-bb.sh"`. Есть [отдельный установщик CLI](scripts/executable_setup-agent-cli.sh) для машины, где нужны только команды. Внешние MCP для CuaDriver, Dictator и локального поиска заметок устанавливаются отдельно.
- **Colab.** Команда `colab` доступна в обоих профилях. Только личный профиль добавляет `colab-llm`, `colab-safety-stop` и провайдер Colab в OpenCode. Для `colab-llm models` нужен локальный каталог моделей `~/.config/colab-llm/catalog.json`. Dotfiles его не устанавливают.
- **Программы.** Проверь раскладку, Caps Lock, разрешения macOS и вход в аккаунты. Для Poetry команда `poetry config virtualenvs.in-project` должна вернуть `true`.

## Обновление Mac

Для полного обновления проверь незакоммиченные правки во всех нужных репозиториях и запусти `chezmoi update -R`. Команда обновляет и [внешние репозитории](.chezmoiexternal.toml.tmpl). Личный профиль доставляет скиллы и общие правила через [Skillshare](run_after_30-skillshare-sync.sh.tmpl). При конфликте сначала сравни локальную копию с источником.

[Первичная установка заметок](run_once_before_15-notes.sh) пропускает занятый путь. Заметки обновляются отдельно. Генератор Mono работает с `--skip-vault`. Плагины Zsh находятся в `~/.config/oh-my-zsh`, отдельно от `~/.oh-my-zsh`.

## Проверки перед публикацией

- Ключи, данные приложений и содержимое рабочих проектов остаются вне этого репозитория. В chezmoi установлено `add.secrets = "error"`.
- В dotfiles, Neovim и Mono хук [pre-commit](.chezmoitemplates/gitleaks-pre-commit) проверяет подготовленные изменения через Gitleaks. В Neovim он также запускает тесты редактора.
- В dotfiles [хук pre-push](.chezmoitemplates/dotfiles-pre-push) автоматически проверяет историю через Gitleaks и запускает тесты для коммитов, на которые указывают отправляемые ветки и теги. Каждый такой коммит тестируется один раз в отдельной временной копии. Если push только удаляет ветки или теги, хук пропускает проверки.
- Чтобы проверить текущие правки до коммита, можно запустить `bash tests/run.sh` вручную.
- Для изменений сразу в нескольких репозиториях сначала опубликуй зависимости.
