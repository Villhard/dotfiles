#!/bin/bash
# Keep stdin attached to Terminal (including when launched with /bin/bash -c).
set -euo pipefail

fail() { printf '%s\n' "$*" >&2; exit 1; }
[[ "$(uname -s)" == Darwin ]] || fail 'Для установки нужна macOS.'
[[ $# == 0 ]] || fail 'Запусти скрипт без аргументов.'
unset CDPATH
cd "$HOME"

# A fresh Terminal may not yet have Homebrew in PATH.
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
if ! command -v brew >/dev/null; then
  installer=$(curl -qfsSL --proto '=https' --proto-redir '=https' https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)
  [[ -n "$installer" ]] || fail 'Homebrew вернул пустой установщик.'
  /bin/bash -c "$installer"
fi
brew_env=$(brew shellenv bash)
eval "$brew_env"
command -v chezmoi >/dev/null || brew install chezmoi
if ! command -v git >/dev/null || { [[ "$(command -v git)" == /usr/bin/git ]] && ! xcode-select -p >/dev/null 2>&1; }; then
  brew install git
fi

source_dir=$(chezmoi source-path)
config=$(chezmoi execute-template '{{ .chezmoi.configFile }}')
[[ "$source_dir" == /* && "$config" == /* ]] || fail 'Не удалось определить пути chezmoi.'
if [[ -e "$source_dir/.git" ]]; then
  origin=$(git -C "$source_dir" config --local --get remote.origin.url) || fail 'У репозитория chezmoi нет origin.'
  case "${origin%.git}" in
    https://github.com/Villhard/dotfiles|https://Villhard@github.com/Villhard/dotfiles|git@github.com:Villhard/dotfiles|ssh://git@github.com/Villhard/dotfiles) ;;
    *) fail 'В каталоге chezmoi другой репозиторий. Проверь chezmoi source-path.' ;;
  esac
elif [[ -e "$source_dir" || -L "$source_dir" ]]; then
  fail 'Каталог chezmoi уже занят. Проверь chezmoi source-path.'
fi

check_repos() {
  local repo
  for repo in agent-harness notes; do
    GIT_TERMINAL_PROMPT=0 git ls-remote --exit-code "${1}Villhard/$repo.git" HEAD >/dev/null 2>&1 ||
      { missing=$repo; return 1; }
  done
}

read_profile() {
  chezmoi execute-template '{{ .personal }} {{ or (get . "githubHTTPS") false }}'
}

if [[ -e "$config" || -L "$config" ]]; then
  [[ -f "$config" && -e "$source_dir/.git" ]] || fail 'Проверь существующий конфиг и репозиторий chezmoi.'
  profile=$(read_profile)
  case "$profile" in
    # Switching off personal can leave githubHTTPS set from a previous login.
    'false false'|'false true') https=false; echo 'Сохранён публичный профиль.' ;;
    'true true') https=true; echo 'Сохранён личный профиль с HTTPS.' ;;
    'true false')
      https=false
      echo 'Сохранён личный профиль с SSH.'
      check_repos git@github.com: || fail "Нет доступа к Villhard/$missing по SSH. Проверь доступ и повтори запуск." ;;
    *) fail 'Не удалось определить сохранённый профиль. Проверь chezmoi edit-config.' ;;
  esac
else
  printf '%s\n' '1. Личный Mac с моими скиллами и заметками' \
                '2. Публичный Mac без личных репозиториев'
  printf 'Выбери 1 или 2 > '
  read -r choice || fail 'Запусти установку в Terminal.'
  case "$choice" in
    1) personal=true ;;
    2) personal=false ;;
    *) fail 'Нужно выбрать 1 или 2. Запусти скрипт ещё раз.' ;;
  esac
  https=false
  if [[ "$personal" == true ]] && ! GIT_SSH_COMMAND='ssh -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=5' check_repos git@github.com:; then
    echo 'Готового доступа по SSH нет. Использую GitHub через HTTPS.'
    https=true
  fi
  DOTFILES_GITHUB_HTTPS="$https" chezmoi init --promptBool \
    "Clone personal private repos (agent-harness, notes)=$personal" https://github.com/Villhard/dotfiles.git
  [[ "$(read_profile)" == "$personal $https" ]] || fail 'Профиль chezmoi не совпал с выбранным. Установка остановлена.'
fi

# On first apply chezmoi has no history of pre-existing Git settings. Check only
# these files here: --less-interactive also prompts for every recurring script.
for file in .gitconfig .config/gh/config.yml; do
  target="$HOME/$file"
  [[ -e "$target" || -L "$target" ]] || continue
  [[ -f "$target" && ! -L "$target" ]] || fail "Проверь ~/$file. Ожидался обычный файл."
  changes=$(chezmoi status --exclude=externals,scripts "$target")
  [[ -n "$changes" ]] || continue
  printf 'Заменить существующий ~/%s версией из dotfiles? [y/N] ' "$file"
  read -r answer && [[ "$answer" == [yY] ]] || fail "Установка остановлена. Сравни настройки командой chezmoi diff ~/$file."
done

prepare_https() {
  command -v gh >/dev/null || brew install gh
  # Seed the managed defaults before gh creates competing Git and CLI settings.
  if [[ ! -e "$HOME/.gitconfig" && ! -L "$HOME/.gitconfig" ]]; then
    chezmoi apply --exclude=externals,scripts "$HOME/.gitconfig"
  fi
  if [[ ! -e "$HOME/.config/gh/config.yml" && ! -L "$HOME/.config/gh/config.yml" ]]; then
    chezmoi apply --exclude=externals,scripts "$HOME/.config/gh"
  fi
  # A pre-existing gitconfig may not yet use gh. Keep the caller's Git settings
  # and use the GitHub helper only for login, access checks and the first apply.
  local n=${GIT_CONFIG_COUNT:-0} helper
  [[ "$n" =~ ^(0|[1-9][0-9]*)$ ]] || fail 'Проверь GIT_CONFIG_COUNT.'
  for helper in '' '!gh auth git-credential'; do
    export "GIT_CONFIG_KEY_$n=credential.https://github.com.helper" "GIT_CONFIG_VALUE_$n=$helper"
    n=$((n+1))
  done
  export GIT_CONFIG_COUNT=$n
  if ! gh auth status --hostname github.com >/dev/null 2>&1; then
    echo 'Подтверди вход в GitHub в браузере. Нужен доступ к agent-harness и notes.'
    gh auth login --hostname github.com --web --git-protocol https
  fi
  check_repos https://github.com/ || fail "Нет доступа к Villhard/$missing по HTTPS. Проверь аккаунт GitHub и повтори запуск."
}

(
  if [[ "$https" == true ]]; then prepare_https; fi
  chezmoi apply
)
mise install
echo 'Настройки применены. Открой новую вкладку Terminal и выполни dotfiles-doctor.'
