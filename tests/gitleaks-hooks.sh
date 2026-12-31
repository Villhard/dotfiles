#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$root"
chezmoi execute-template --source="$root" --override-data '{"ci":false}' < "$root/run_onchange_after_45-gitleaks-hooks.sh.tmpl" > "$tmp/install"
export HOME="$tmp" GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE
unset XDG_CONFIG_HOME XDG_DATA_HOME XDG_CACHE_HOME XDG_STATE_HOME
repo="$HOME/.local/share/chezmoi"
export CHEZMOI_SOURCE_DIR="$repo"
git init -q "$repo"
cd "$repo"
git config user.name test
git config user.email test@example.org
hook=.git/hooks/pre-commit
bash "$tmp/install"
cmp "$root/.chezmoitemplates/gitleaks-pre-commit" "$hook"
test -x "$hook"
file=private_dot_t3/private_userdata/private_keybindings.json
mkdir -p "$(dirname "$file")"
cp "$root/$file" "$file"
cp "$root/.gitleaks.toml" .
git add "$file" .gitleaks.toml
git commit -qm clean
echo "PASS: real keybindings"

git_bin=$(command -v git)
blocked() {
  if PATH="${2:-$PATH}" "$git_bin" commit -qm blocked > "$tmp/log" 2>&1; then
    echo "Unexpected commit success ($1)" >&2
    exit 1
  fi
  grep -qi "$1" "$tmp/log" || { cat "$tmp/log" >&2; exit 1; }
  echo "PASS: blocked ($1)"
}

fake=$(printf '%s%s' 'f8N2m6Rq1' 'X4t9Wp3Z7s5')
sed "2a\\
    \"api_key\": \"$fake\",
" "$root/$file" > "$file"
git add "$file"
blocked 'leaks found'
git restore --staged --worktree "$file"
mkdir "$tmp/empty"
touch example
git add example
blocked "install gitleaks" "$tmp/empty"
mv .gitleaks.toml "$tmp/config"
blocked 'missing .gitleaks.toml'
mv "$tmp/config" .gitleaks.toml
nvim="$HOME/.config/nvim"
git init -q "$nvim"
git init -q "$HOME/.config/mono-theme"
bash "$tmp/install"
(
  cd "$nvim"
  git config user.name test
  git config user.email test@example.org
  mkdir tests
  cat > tests/run.sh <<'TEST'
set -eu
test -z "${GIT_INDEX_FILE:-}${GIT_DIR:-}${GIT_WORK_TREE:-}"
echo ran >> "$HOME/runs"
if test -f fail; then echo 'Neovim test failure' >&2; exit 1; fi
TEST
  git add tests/run.sh
  touch fail
  blocked 'Neovim test failure'
  rm fail
  git commit -qm clean
  test "$(wc -l < "$HOME/runs" | tr -d ' ')" = 2
  echo "PASS: nvim tests run on each commit"
)
git -C "$HOME/.config/mono-theme" -c user.name=test -c user.email=test@example.org commit --allow-empty -qm clean
echo "PASS: mono-theme does not require Neovim tests"

for project in nvim mono-theme; do
  (
    cd "$HOME/.config/$project"
    printf '%s.%s\n' '192.0.2' '81' > example.txt
    git add example.txt
    if .git/hooks/pre-commit >"$tmp/log" 2>&1; then exit 1; fi
    grep -qi 'leaks found' "$tmp/log" || { cat "$tmp/log" >&2; exit 1; }
    git rm -q -f example.txt
    echo "PASS: dotfiles privacy rules checked in $project"
  )
done

shared="$tmp/shared hooks"
mkdir "$shared"
if GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0="$shared" bash "$tmp/install" 2>"$tmp/error"; then exit 1; fi
grep -q 'core.hooksPath' "$tmp/error"
test -z "$(ls -A "$shared")"
echo "PASS: no writes to shared hooks"

mv .git/hooks .git/hooks-local
ln -s "$shared" .git/hooks
if bash "$tmp/install" 2>"$tmp/error"; then exit 1; fi
grep -q 'core.hooksPath' "$tmp/error"
test -z "$(ls -A "$shared")"
unlink .git/hooks
mv .git/hooks-local .git/hooks
echo "PASS: no writes through a linked hooks directory"

echo '# foreign hook' > "$hook"
if bash "$tmp/install" 2>"$tmp/error"; then exit 1; fi
grep -q 'Refusing to overwrite' "$tmp/error"
grep -qx '# foreign hook' "$hook"
echo "PASS: preserved foreign hook"

push_hook=.git/hooks/pre-push
cmp "$root/.chezmoitemplates/dotfiles-pre-push" "$push_hook"
test -x "$push_hook"
test ! -e "$nvim/.git/hooks/pre-push"
test ! -e "$HOME/.config/mono-theme/.git/hooks/pre-push"
echo "PASS: pre-push installed only in dotfiles"

git init -q --bare "$tmp/remote.git"
git remote add origin "$tmp/remote.git"
mkdir tests
cat > tests/run.sh <<'TEST'
set -eu
echo ran >> "$HOME/push-runs"
if test -f fail; then echo 'Dotfiles test failure' >&2; exit 1; fi
TEST
touch fail
if git push -q origin HEAD:refs/heads/check > "$tmp/log" 2>&1; then exit 1; fi
grep -q 'Dotfiles test failure' "$tmp/log"
test -z "$(git ls-remote origin)"
echo "PASS: failed tests block push"

rm fail
git push -q origin HEAD:refs/heads/check HEAD:refs/heads/second
test "$(git ls-remote origin refs/heads/check | cut -f1)" = "$(git rev-parse HEAD)"
test "$(wc -l < "$HOME/push-runs" | tr -d ' ')" = 2
echo "PASS: one run for multiple refs"

touch fail
git push -q origin --delete second
test "$(wc -l < "$HOME/push-runs" | tr -d ' ')" = 2
echo "PASS: deletion-only push skips tests"

cp "$root/.chezmoitemplates/gitleaks-pre-commit" "$hook"
echo '# foreign push hook' > "$push_hook"
if bash "$tmp/install" 2>"$tmp/error"; then exit 1; fi
grep -q 'Refusing to overwrite' "$tmp/error"
grep -qx '# foreign push hook' "$push_hook"
echo "PASS: preserved foreign pre-push hook"

export CHEZMOI_SOURCE_DIR="$HOME/alternate source"
git init -q "$CHEZMOI_SOURCE_DIR"
bash "$tmp/install"
cmp "$root/.chezmoitemplates/dotfiles-pre-push" "$CHEZMOI_SOURCE_DIR/.git/hooks/pre-push"
cmp "$root/.chezmoitemplates/gitleaks-pre-commit" "$CHEZMOI_SOURCE_DIR/.git/hooks/pre-commit"
grep -qx '# foreign push hook' "$push_hook"
echo "PASS: custom source leaves the default checkout alone"
