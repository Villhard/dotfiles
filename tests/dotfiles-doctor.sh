#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
DOCTOR="${DOCTOR:-$REPO_ROOT/private_dot_local/bin/executable_dotfiles-doctor}"
TEMPLATE_SRC="$REPO_ROOT/.chezmoitemplates/gitleaks-pre-commit"

if [[ ! -f "$DOCTOR" ]]; then
  echo "FAIL: dotfiles-doctor script not found at $DOCTOR" >&2
  exit 1
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf -- "$TMP_DIR"' EXIT

TEST_HOME="$TMP_DIR/home"
FAKE_BIN="$TMP_DIR/bin"
REMOTES_DIR="$TMP_DIR/remotes"
mkdir -p \
  "$FAKE_BIN" \
  "$REMOTES_DIR" \
  "$TEST_HOME/.config/secrets" \
  "$TEST_HOME/.config/mono-theme" \
  "$TEST_HOME/.config/skillshare/skills/writing-for-agents/scripts" \
  "$TEST_HOME/.local/bin" \
  "$TEST_HOME/.local/share/chezmoi/scripts" \
  "$TEST_HOME/.local/share/chezmoi/.chezmoitemplates"

# Secrets fixture (synthetic test data only)
chmod 700 "$TEST_HOME/.config/secrets"
printf 'export DUMMY=1\n' > "$TEST_HOME/.config/secrets/env"
printf '1\n' > "$TEST_HOME/.config/secrets/dummy"
printf '["dummy"]\n' > "$TEST_HOME/.config/secrets/.managed-keys.json"
chmod 600 \
  "$TEST_HOME/.config/secrets/env" \
  "$TEST_HOME/.config/secrets/dummy" \
  "$TEST_HOME/.config/secrets/.managed-keys.json"

# Brewfile, hook template, mono-theme script
printf 'brew "git"\n' > "$TEST_HOME/.local/share/chezmoi/Brewfile"
cat > "$TEST_HOME/.local/share/chezmoi/scripts/macos-settings.sh" <<'SH'
set -eu
test "$1" = --check
test "$#" = 1
if [[ "${FAKE_MAC_DRIFT:-}" == defaults ]]; then
  echo "unexpected setting in defaults"
  exit 1
fi
SH
cp "$TEMPLATE_SRC" "$TEST_HOME/.local/share/chezmoi/.chezmoitemplates/gitleaks-pre-commit"
cp "$REPO_ROOT/.chezmoitemplates/dotfiles-pre-push" "$TEST_HOME/.local/share/chezmoi/.chezmoitemplates/"
cat > "$TEST_HOME/.config/mono-theme/mono.py" <<'PY'
import os
import sys
if "--skip-vault" not in sys.argv or "--check" not in sys.argv:
    sys.exit("doctor must check the Mac theme without inspecting the vault")
sys.exit(1 if os.getenv("FAKE_MONO_DRIFT") else 0)
PY
sync="$TEST_HOME/.config/skillshare/skills/writing-for-agents/scripts/sync-harness.sh"
cat > "$sync" <<'SH'
#!/bin/sh
[ "$*" = --check ] && [ "${FAKE_SYNCED:-true}" = true ]
SH
chmod 755 "$sync"

# Synthetic git repos with local bare upstreams
export GIT_CONFIG_NOSYSTEM=1
export GIT_CONFIG_GLOBAL=/dev/null
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE

make_repo() {
  local repo_path="$1"
  local name
  name="$(basename "$repo_path")"
  local bare="$REMOTES_DIR/$name.git"

  mkdir -p "$repo_path"
  git init -q --bare "$bare"
  git init -q "$repo_path"
  git -C "$repo_path" config user.name "Test User"
  git -C "$repo_path" config user.email "test@example.com"
  if [[ ! -f "$repo_path/README.md" ]]; then
    printf '# %s\n' "$name" > "$repo_path/README.md"
  fi
  git -C "$repo_path" add -A
  git -C "$repo_path" commit -qm "initial"
  git -C "$repo_path" remote add origin "$bare"
  local branch
  branch="$(git -C "$repo_path" rev-parse --abbrev-ref HEAD)"
  git -C "$repo_path" push -qu origin "$branch"
}

for r in \
  "$TEST_HOME/.local/share/chezmoi" \
  "$TEST_HOME/.config/nvim" \
  "$TEST_HOME/.config/mono-theme" \
  "$TEST_HOME/.config/skillshare" \
  "$TEST_HOME/Documents/notes"; do
  make_repo "$r"
done

install_test_hooks() {
  for r in \
    "$TEST_HOME/.local/share/chezmoi" \
    "$TEST_HOME/.config/nvim" \
    "$TEST_HOME/.config/mono-theme"; do
    local hook_rel
    hook_rel="$(git -C "$r" rev-parse --git-path hooks/pre-commit)"
    local hook_path="$r/$hook_rel"
    mkdir -p "$(dirname "$hook_path")"
    cp "$TEMPLATE_SRC" "$hook_path"
    chmod 755 "$hook_path"
  done
  cp "$REPO_ROOT/.chezmoitemplates/dotfiles-pre-push" "$TEST_HOME/.local/share/chezmoi/.git/hooks/pre-push"
  chmod 755 "$TEST_HOME/.local/share/chezmoi/.git/hooks/pre-push"
}
install_test_hooks

# Fake CLI binaries
cat > "$FAKE_BIN/chezmoi" <<'SH'
#!/usr/bin/env bash
if [[ "$1" == source-path ]]; then
  echo "${FAKE_SOURCE:-$HOME/.local/share/chezmoi}"
  exit 0
fi
if [[ "$1" == execute-template ]]; then
  echo "${FAKE_PERSONAL:-true}"
  exit 0
fi
rc="${FAKE_CHEZMOI_RC:-0}"
if [[ "$rc" -ne 0 ]]; then
  echo "chezmoi: simulated error" >&2
  exit "$rc"
fi
exit 0
SH

cat > "$FAKE_BIN/brew" <<'SH'
#!/usr/bin/env bash
if [[ "$1" == --prefix ]]; then echo "$HOME/homebrew"; fi
exit 0
SH

# Simulate a system Python that cannot run the theme generator.
mkdir -p "$TEST_HOME/homebrew/bin"
ln -s "$(command -v python3)" "$TEST_HOME/homebrew/bin/python3"
cat > "$FAKE_BIN/python3" <<'SH'
#!/bin/sh
case "$1" in */mono.py) exit 42 ;; esac
exec "$HOME/homebrew/bin/python3" "$@"
SH

cat > "$FAKE_BIN/gitleaks" <<'SH'
#!/usr/bin/env bash
exit 0
SH

chmod 755 "$FAKE_BIN"/*

run_doctor() {
  local out_file="$1"
  shift
  local rc=0
  env \
    HOME="$TEST_HOME" \
    PATH="$FAKE_BIN:$PATH" \
    "$@" \
    bash "$DOCTOR" >"$out_file" 2>&1 || rc=$?
  return "$rc"
}

passed=0
fail() {
  echo "FAIL: $*" >&2
  exit 1
}

# 1. chezmoi status error (exit 1) with empty stdout
echo "[1/9] chezmoi status failure with empty stdout..."
out="$TMP_DIR/t1.out"
if run_doctor "$out" FAKE_CHEZMOI_RC=1; then
  cat "$out" >&2
  fail "scenario 1: expected non-zero exit when chezmoi status fails"
fi
grep -q 'chezmoi status failed' "$out" || { cat "$out" >&2; fail "scenario 1: missing chezmoi failure warning"; }
passed=$((passed + 1))

# 2. Missing / non-executable pre-commit hook in one of the 3 public repos
echo "[2/9] missing and non-executable pre-commit hook in public repo..."
nvim_hook="$TEST_HOME/.config/nvim/$(git -C "$TEST_HOME/.config/nvim" rev-parse --git-path hooks/pre-commit)"
chmod 644 "$nvim_hook"
out="$TMP_DIR/t2a.out"
if run_doctor "$out"; then
  cat "$out" >&2
  fail "scenario 2a: expected non-zero exit for non-executable pre-commit hook"
fi
grep -q 'pre-commit hook is not executable' "$out" || { cat "$out" >&2; fail "scenario 2a: missing non-executable hook warning"; }

rm -f "$nvim_hook"
out="$TMP_DIR/t2b.out"
if run_doctor "$out"; then
  cat "$out" >&2
  fail "scenario 2b: expected non-zero exit for missing pre-commit hook"
fi
grep -q 'pre-commit hook missing' "$out" || { cat "$out" >&2; fail "scenario 2b: missing hook warning"; }
install_test_hooks
shared="$TMP_DIR/shared hooks"
mkdir "$shared"
cp "$nvim_hook" "$shared/pre-commit"
git -C "$TEST_HOME/.config/nvim" config core.hooksPath "$shared"
if run_doctor "$out"; then fail "accepted a shared hook with matching contents"; fi
grep -q 'pre-commit hook outside the repository' "$out" || fail "missing shared hook warning"
git -C "$TEST_HOME/.config/nvim" config --unset core.hooksPath
passed=$((passed + 1))

# 3. Completely healthy environment
echo "[3/9] healthy environment..."
out="$TMP_DIR/t3.out"
if ! run_doctor "$out"; then
  cat "$out" >&2
  fail "scenario 3: expected exit 0 for healthy environment"
fi
grep -q 'All checks passed.' "$out" || { cat "$out" >&2; fail "scenario 3: missing 'All checks passed.'"; }
if run_doctor "$TMP_DIR/drift" FAKE_MAC_DRIFT=defaults; then fail "missed macOS drift"; fi
grep -q "unexpected setting in defaults" "$TMP_DIR/drift" || fail "missing macOS detail"
if run_doctor "$TMP_DIR/theme" FAKE_MONO_DRIFT=1; then fail "missed Mac theme drift"; fi
grep -q 'mono-theme drift detected' "$TMP_DIR/theme" || fail "missing theme warning"
test ! -e "$TEST_HOME/.local/state/dotfiles-doctor" || fail "regular check saved decisions"
passed=$((passed + 1))

echo "[4/9] inherited Git state points at a different checkout..."
git init -q "$TMP_DIR/outside"
run_doctor "$out" GIT_DIR="$TMP_DIR/outside/.git" GIT_WORK_TREE="$TMP_DIR/outside" \
  GIT_INDEX_FILE="$TMP_DIR/outside/.git/index" || fail "external Git environment redirected repository checks"
grep -q 'chezmoi: pre-push hook installed' "$out" || fail "did not verify the dotfiles hook"
passed=$((passed + 1))

echo "[5/9] unsynced agent rules..."
if run_doctor "$out" FAKE_SYNCED=false; then fail "missed Skillshare drift"; fi
grep -q 'Skillshare global sync incomplete' "$out" || fail "missing sync warning"
passed=$((passed + 1))

echo "[6/9] missing dotfiles pre-push hook..."
rm "$TEST_HOME/.local/share/chezmoi/.git/hooks/pre-push"
if run_doctor "$out"; then fail "missed missing pre-push hook"; fi
grep -q 'pre-push hook missing' "$out" || fail "missing pre-push warning"
install_test_hooks
passed=$((passed + 1))

echo "[7/9] only dotfiles checks for uncommitted changes..."
printf 'draft\n' >> "$TEST_HOME/Documents/notes/README.md"
printf 'draft\n' > "$TEST_HOME/.config/skillshare/draft.md"
for repo in "$TEST_HOME/.config/nvim" "$TEST_HOME/.config/mono-theme"; do
  printf 'draft\n' >> "$repo/README.md"
  git -C "$repo" add README.md
done
run_doctor "$out" || { cat "$out" >&2; fail "unrelated drafts broke the Mac check"; }
printf 'edit\n' >> "$TEST_HOME/.local/share/chezmoi/README.md"
if run_doctor "$out"; then fail "missed local dotfiles edits"; fi
grep -q 'chezmoi: dirty=1' "$out" || fail "missing dotfiles warning"
git -C "$TEST_HOME/.local/share/chezmoi" restore --worktree README.md
git -C "$TEST_HOME/Documents/notes" commit -qam 'local note'
if run_doctor "$out"; then fail "missed unpushed commit"; fi
grep -q 'notes: unpushed=1' "$out" || fail "missing unpushed commit warning"
passed=$((passed + 1))

echo "[8/9] public profile without private repos or secrets..."
mv "$TEST_HOME/.config/secrets" "$TMP_DIR/secrets"
mv "$TEST_HOME/.config/skillshare" "$TMP_DIR/skillshare"
mv "$TEST_HOME/Documents/notes" "$TMP_DIR/notes"
run_doctor "$out" FAKE_PERSONAL=false FAKE_SYNCED=false || {
  cat "$out" >&2
  fail "public installation reported missing private components"
}
passed=$((passed + 1))

echo "[9/9] custom chezmoi source..."
mv "$TEST_HOME/.local/share/chezmoi" "$TEST_HOME/alternate source"
run_doctor "$out" FAKE_PERSONAL=false FAKE_SOURCE="$TEST_HOME/alternate source" || {
  cat "$out" >&2
  fail "did not use the configured source for Brewfile, helpers and hooks"
}
passed=$((passed + 1))

test "$passed" -eq 9
echo "PASS: all $passed/9 dotfiles-doctor tests succeeded."
