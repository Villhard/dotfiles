#!/usr/bin/env bash
set -euo pipefail

unset CDPATH
root=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$root"
export HOME="$tmp" GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
git_vars=$(git rev-parse --local-env-vars)
for var in $git_vars; do unset "$var"; done
unset XDG_CONFIG_HOME XDG_DATA_HOME XDG_CACHE_HOME XDG_STATE_HOME
chezmoi execute-template --source="$root" < "$root/run_onchange_after_45-gitleaks-hooks.sh.tmpl" > "$tmp/install"
repo="$HOME/.local/share/chezmoi"
export CHEZMOI_SOURCE_DIR="$repo"
git init -q "$repo"
cd "$repo"
git config user.name test
git config user.email test@example.org
hook=.git/hooks/pre-commit
git init -q "$tmp/other"
GIT_DIR="$tmp/other/.git" GIT_WORK_TREE="$repo" bash "$tmp/install"
test ! -e "$tmp/other/.git/hooks/pre-commit"
test ! -e "$tmp/other/.git/hooks/pre-push"
test -x "$hook"
echo "PASS: inherited Git directory cannot redirect hook installation"
bash "$tmp/install"
cmp "$root/.chezmoitemplates/gitleaks-pre-commit" "$hook"
test -x "$hook"
ln "$hook" "$tmp/before-commit"
ln .git/hooks/pre-push "$tmp/before-push"
bash "$tmp/install"
test "$hook" -ef "$tmp/before-commit"
test .git/hooks/pre-push -ef "$tmp/before-push"
echo "PASS: reinstallation leaves matching hooks intact"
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
cp "$root/.chezmoitemplates/gitleaks-pre-commit" "$hook"
mkdir tests
cat > tests/run.sh <<'TEST'
set -eu
cd "$(dirname "$0")/.."
test -f .gitleaks.toml
test ! -e "$HOME/caller-home"
test -z "${QA_PARENT:-}${XDG_CONFIG_HOME:-}${RESTIC_REPOSITORY:-}${GIT_DIR:-}"
echo "fixture suite started"
if test -f fail; then echo 'Dotfiles test failure' >&2; exit 1; fi
TEST
touch fail
git add tests/run.sh fail
git commit -qm "fixture: failing test in outgoing commit"
broken=$(git rev-parse HEAD)
rm fail
if git push -q origin HEAD:refs/heads/check > "$tmp/log" 2>&1; then
  echo "An uncommitted fix masked a broken commit" >&2
  exit 1
fi
grep -q 'Dotfiles test failure' "$tmp/log"
test -z "$(git ls-remote origin)"
echo "PASS: unstaged fixes do not mask a broken outgoing commit"

git add -u fail
git commit -qm "fixture: passing tests"
good=$(git rev-parse HEAD)
git tag -a qa-tag -m "fixture tag"
touch fail
echo "exit 1" > tests/run.sh
mkdir -p "$tmp/redirect/tests"
touch "$HOME/caller-home"
CDPATH="$tmp/redirect" QA_PARENT=sentinel XDG_CONFIG_HOME="$tmp/redirect" RESTIC_REPOSITORY=sentinel \
  git -c core.autocrlf=true push -q origin HEAD:refs/heads/check HEAD:refs/heads/second refs/tags/qa-tag \
  >"$tmp/log" 2>&1 || { cat "$tmp/log" >&2; exit 1; }
test "$(git ls-remote origin refs/heads/check | cut -f1)" = "$(git rev-parse HEAD)"
test "$(grep -c 'fixture suite started' "$tmp/log")" = 1
grep -q 'exit 1' tests/run.sh
test -e fail
echo "PASS: same commit tested once for branches and annotated tag, dirty files preserved"

git push -q origin --delete second >"$tmp/log" 2>&1
if grep -q 'fixture suite started' "$tmp/log"; then exit 1; fi
echo "PASS: deletion-only push skips tests"

rm fail
git restore tests/run.sh
if git push -q origin "$good:refs/heads/new" "$broken:refs/heads/old" >"$tmp/log" 2>&1; then
  echo "A different failing tip went untested" >&2
  exit 1
fi
grep -q 'Dotfiles test failure' "$tmp/log"
test -z "$(git ls-remote origin refs/heads/new refs/heads/old)"
echo "PASS: another outgoing commit can block the whole push"

# A clean tree with a prohibited value only in its ancestry. These synthetic
# objects are confined to the throwaway repository, never a real credential.
printf '%s.%s\n' '192.0.2' '81' > example.txt
git add example.txt
past=$(git commit-tree "$(git write-tree)" -p "$good" -m "fixture: prohibited value")
tip=$(git commit-tree "$(git rev-parse "$good^{tree}")" -p "$past" -m "fixture: value removed")
side=$(git commit-tree "$(git rev-parse "$good^{tree}")" -p "$good" -m "fixture: clean side branch")
merged=$(git commit-tree "$(git write-tree)" -p "$good" -p "$side" -m "fixture: value added by merge")
printf '[extend]\nuseDefault = true\n' > .gitleaks.toml
git add .gitleaks.toml
older=$(git commit-tree "$(git write-tree)" -p "$good" -m "fixture: old rules")
git restore --staged --worktree .gitleaks.toml
git rm -q -f example.txt
if git push -q origin "$tip:refs/heads/history" >"$tmp/log" 2>&1; then
  echo "Historical finding was not blocked" >&2
  exit 1
fi
grep -qi 'leaks found' "$tmp/log"
test -z "$(git ls-remote origin refs/heads/history)"
if grep -q 'fixture suite started' "$tmp/log"; then exit 1; fi
echo "PASS: history of a non-HEAD commit scanned before tests"

if git push -q origin "$older:refs/heads/older" >"$tmp/log" 2>&1; then
  echo "Older rules bypassed current restrictions" >&2
  exit 1
fi
grep -qi 'leaks found' "$tmp/log"
test -z "$(git ls-remote origin refs/heads/older)"
echo "PASS: the current rules also apply to old branches"

if git -c diff.external=false push -q origin "$merged:refs/heads/merge" >"$tmp/log" 2>&1; then
  echo "A finding introduced by a merge went undetected" >&2
  exit 1
fi
grep -qi 'leaks found' "$tmp/log"
echo "PASS: merge-only changes scanned with native Git diffs"

mv tests/run.sh tests/alternate
ln -s alternate tests/run.sh
git add tests/run.sh tests/alternate
linked=$(git commit-tree "$(git write-tree)" -p "$good" -m "fixture: linked runner")
git restore --staged --worktree tests/run.sh tests/alternate
if git -c core.symlinks=false push -q origin "$linked:refs/heads/link" >"$tmp/log" 2>&1; then
  echo "A symlink was accepted as the test runner" >&2
  exit 1
fi
grep -q 'missing or linked tests/run.sh' "$tmp/log"
echo "PASS: symlink checks are independent of checkout settings"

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
