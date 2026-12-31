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
  "$TEST_HOME/.local/share/chezmoi/.chezmoitemplates" \
  "$TEST_HOME/Library/LaunchAgents"

# Secrets fixture (synthetic test data only)
chmod 700 "$TEST_HOME/.config/secrets"
printf 'export DUMMY=1\n' > "$TEST_HOME/.config/secrets/env"
printf 'test-only-passphrase\n' > "$TEST_HOME/.config/secrets/restic_password"
printf '["restic_password"]\n' > "$TEST_HOME/.config/secrets/.managed-keys.json"
chmod 600 \
  "$TEST_HOME/.config/secrets/env" \
  "$TEST_HOME/.config/secrets/restic_password" \
  "$TEST_HOME/.config/secrets/.managed-keys.json"

# Brewfile, hook template, mono-theme script, LaunchAgent plist
printf 'brew "git"\n' > "$TEST_HOME/.local/share/chezmoi/Brewfile"
cp "$REPO_ROOT/scripts/dotfiles-coverage.py" "$TEST_HOME/.local/share/chezmoi/scripts/"
cp "$REPO_ROOT/scripts/backup-postgres.py" "$TEST_HOME/.local/share/chezmoi/scripts/"
cat > "$TEST_HOME/.local/share/chezmoi/scripts/macos-settings.sh" <<'SH'
set -eu
test "$1" = --check
if [[ "$2" == caches ]]; then test "${FAKE_PERSONAL:-true}" = true; fi
if [[ "$2" == "${FAKE_MAC_DRIFT:-}" ]]; then
  echo "unexpected setting in $2"
  exit 1
fi
SH
cp "$REPO_ROOT/private_dot_local/bin/executable_backup-mac" "$TEST_HOME/.local/bin/backup-mac"
chmod 755 "$TEST_HOME/.local/bin/backup-mac"
cp "$TEMPLATE_SRC" "$TEST_HOME/.local/share/chezmoi/.chezmoitemplates/gitleaks-pre-commit"
cp "$REPO_ROOT/.chezmoitemplates/dotfiles-pre-push" "$TEST_HOME/.local/share/chezmoi/.chezmoitemplates/"
cat > "$TEST_HOME/.config/mono-theme/mono.py" <<'PY'
import os
import sys
if os.getenv("FAKE_PERSONAL") == "false" and "--skip-vault" not in sys.argv:
    sys.exit("public profile should not inspect a private vault")
if "--check" in sys.argv:
    sys.exit(0)
sys.exit(1)
PY
printf '<plist version="1.0"><dict/></plist>\n' > "$TEST_HOME/Library/LaunchAgents/com.willhard.restic-backup.plist"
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
exit 0
SH

cat > "$FAKE_BIN/rclone" <<'SH'
#!/usr/bin/env bash
if [[ "${1:-}" == "listremotes" ]]; then
  echo "yandex:"
  exit 0
fi
exit 0
SH

cat > "$FAKE_BIN/plutil" <<'SH'
#!/usr/bin/env bash
exit 0
SH

cat > "$FAKE_BIN/gitleaks" <<'SH'
#!/usr/bin/env bash
exit 0
SH

cat > "$FAKE_BIN/launchctl" <<'SH'
#!/usr/bin/env bash
mode="${FAKE_LAUNCHCTL_MODE:-ok_never}"
case "$mode" in
  ok_never)
    cat <<'EOF'
gui/501/com.willhard.restic-backup = {
	runs = 0
	last exit code = (never exited)
}
EOF
    exit 0
    ;;
  unloaded)
    echo "Could not find service \"com.willhard.restic-backup\"" >&2
    exit 1
    ;;
  nonzero_exit)
    cat <<'EOF'
gui/501/com.willhard.restic-backup = {
	runs = 1
	last exit code = 1
}
EOF
    exit 0
    ;;
  signaled)
    printf 'gui/501/example = {\n\truns = 1\n\tlast terminating signal = Terminated: 15\n}\n'
    exit 0
    ;;
  *)
    echo "unknown launchctl mode: $mode" >&2
    exit 2
    ;;
esac
SH

cat > "$FAKE_BIN/restic" <<'SH'
#!/usr/bin/env bash
mode="${FAKE_RESTIC_MODE:-ok}"
case "$mode" in
  ok)
    ts="$(python3 -c 'from datetime import datetime, timedelta, timezone; print((datetime.now(timezone.utc) - timedelta(hours=2)).isoformat())')"
    printf '[{"group_key":{"tags":["mac-backup"]},"snapshots":[{"time":"%s","short_id":"aaaa1111"}]}]\n' "$ts"
    exit 0
    ;;
  stale)
    ts="$(python3 -c 'from datetime import datetime, timedelta, timezone; print((datetime.now(timezone.utc) - timedelta(hours=37)).isoformat())')"
    printf '[{"group_key":{"tags":["mac-backup"]},"snapshots":[{"time":"%s","short_id":"bbbb2222"}]}]\n' "$ts"
    exit 0
    ;;
  postgres)
    [[ " $* " == *" --tag mac-backup "* && " $* " == *" --tag mac-postgres "* ]] || exit 2
    ts="$(date -u '+%Y-%m-%dT%H:%M:%S.000000001Z')"
    printf '[{"group_key":{"tags":["mac-backup"]},"snapshots":[{"time":"%s"}]},{"group_key":{"tags":["mac-postgres"]},"snapshots":[{"time":"%s"}]}]\n' "$ts" "${FAKE_PG_TIME:-$ts}"
    exit 0
    ;;
  future)
    printf '[{"tags":["mac-backup"],"time":"2099-12-31T12:34:56Z"}]\n'
    exit 0
    ;;
  empty)
    printf '[]\n'
    exit 0
    ;;
  auth_err)
    echo "Fatal: wrong password or no key found (TEST_PRIVATE_REPOSITORY_DETAIL)" >&2
    exit 1
    ;;
  *)
    echo "unknown restic mode: $mode" >&2
    exit 2
    ;;
esac
SH

chmod 755 "$FAKE_BIN"/*

run_doctor() {
  local out_file="$1"
  shift
  local rc=0
  env \
    HOME="$TEST_HOME" \
    PATH="$FAKE_BIN:$PATH" \
    RESTIC_REPOSITORY="rclone:yandex:backups/mac-restic" \
    RESTIC_PASSWORD_FILE="$TEST_HOME/.config/secrets/restic_password" \
    RESTIC_MAX_AGE_HOURS="36" \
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
echo "[1/18] chezmoi status failure with empty stdout..."
out="$TMP_DIR/t1.out"
if run_doctor "$out" FAKE_CHEZMOI_RC=1; then
  cat "$out" >&2
  fail "scenario 1: expected non-zero exit when chezmoi status fails"
fi
grep -q 'chezmoi status failed' "$out" || { cat "$out" >&2; fail "scenario 1: missing chezmoi failure warning"; }
passed=$((passed + 1))

# 2. Snapshot 37h old
echo "[2/18] stale restic snapshot (37h old)..."
out="$TMP_DIR/t2.out"
if run_doctor "$out" FAKE_RESTIC_MODE=stale; then
  cat "$out" >&2
  fail "scenario 2: expected non-zero exit for 37h old snapshot"
fi
grep -q 'stale' "$out" || { cat "$out" >&2; fail "scenario 2: missing stale warning"; }
passed=$((passed + 1))

# 3. Empty JSON array [] from restic
echo "[3/18] empty restic snapshot array..."
out="$TMP_DIR/t3.out"
if run_doctor "$out" FAKE_RESTIC_MODE=empty; then
  cat "$out" >&2
  fail "scenario 3: expected non-zero exit for empty restic snapshots"
fi
grep -q "no restic snapshots found for tag 'mac-backup'" "$out" || { cat "$out" >&2; fail "scenario 3: missing empty snapshots warning"; }
passed=$((passed + 1))

# 4. restic auth error (exit 1) and output does NOT suggest backup-mac init
echo "[4/18] restic auth error without suggesting backup-mac init..."
out="$TMP_DIR/t4.out"
if run_doctor "$out" FAKE_RESTIC_MODE=auth_err; then
  cat "$out" >&2
  fail "scenario 4: expected non-zero exit on restic auth error"
fi
grep -q 'restic failed' "$out" || { cat "$out" >&2; fail "scenario 4: missing restic failed warning"; }
if grep -q 'TEST_PRIVATE_REPOSITORY_DETAIL' "$out"; then fail "raw restic error leaked into doctor output"; fi
if grep -q 'backup-mac init' "$out"; then
  cat "$out" >&2
  fail "scenario 4: output must NOT suggest 'backup-mac init' on auth error"
fi
passed=$((passed + 1))

# 5. Unregistered LaunchAgent (launchctl print -> exit 1)
echo "[5/18] unregistered LaunchAgent..."
out="$TMP_DIR/t5.out"
if run_doctor "$out" FAKE_LAUNCHCTL_MODE=unloaded; then
  cat "$out" >&2
  fail "scenario 5: expected non-zero exit for unloaded LaunchAgent"
fi
grep -q 'LaunchAgent not loaded' "$out" || { cat "$out" >&2; fail "scenario 5: missing LaunchAgent not loaded warning"; }
passed=$((passed + 1))

# 6. Non-zero last exit code = 1 in LaunchAgent
echo "[6/18] LaunchAgent non-zero last exit code..."
out="$TMP_DIR/t6.out"
if run_doctor "$out" FAKE_LAUNCHCTL_MODE=nonzero_exit; then
  cat "$out" >&2
  fail "scenario 6: expected non-zero exit for LaunchAgent last exit code = 1"
fi
grep -q 'LaunchAgent last exit code = 1' "$out" || { cat "$out" >&2; fail "scenario 6: missing last exit code warning"; }
passed=$((passed + 1))

# 7. Missing / non-executable pre-commit hook in one of the 3 public repos
echo "[7/18] missing and non-executable pre-commit hook in public repo..."
nvim_hook="$TEST_HOME/.config/nvim/$(git -C "$TEST_HOME/.config/nvim" rev-parse --git-path hooks/pre-commit)"
chmod 644 "$nvim_hook"
out="$TMP_DIR/t7a.out"
if run_doctor "$out"; then
  cat "$out" >&2
  fail "scenario 7a: expected non-zero exit for non-executable pre-commit hook"
fi
grep -q 'pre-commit hook is not executable' "$out" || { cat "$out" >&2; fail "scenario 7a: missing non-executable hook warning"; }

rm -f "$nvim_hook"
out="$TMP_DIR/t7b.out"
if run_doctor "$out"; then
  cat "$out" >&2
  fail "scenario 7b: expected non-zero exit for missing pre-commit hook"
fi
grep -q 'pre-commit hook missing' "$out" || { cat "$out" >&2; fail "scenario 7b: missing hook warning"; }
install_test_hooks
shared="$TMP_DIR/shared hooks"
mkdir "$shared"
cp "$nvim_hook" "$shared/pre-commit"
git -C "$TEST_HOME/.config/nvim" config core.hooksPath "$shared"
if run_doctor "$out"; then fail "accepted a shared hook with matching contents"; fi
grep -q 'pre-commit hook outside the repository' "$out" || fail "missing shared hook warning"
git -C "$TEST_HOME/.config/nvim" config --unset core.hooksPath
passed=$((passed + 1))

# 8. Completely healthy environment
echo "[8/18] healthy environment..."
out="$TMP_DIR/t8.out"
if ! run_doctor "$out"; then
  cat "$out" >&2
  fail "scenario 8: expected exit 0 for healthy environment"
fi
grep -q 'All checks passed.' "$out" || { cat "$out" >&2; fail "scenario 8: missing 'All checks passed.'"; }
grep -q 'Setup review: .*new, 0 pending' "$out" || fail "missing setup review"
for group in defaults caches; do
  grep -q "macOS $group match" "$out" || fail "missing macOS $group check"
  if run_doctor "$TMP_DIR/drift" FAKE_MAC_DRIFT="$group"; then fail "missed macOS $group drift"; fi
  grep -q "unexpected setting in $group" "$TMP_DIR/drift" || fail "missing macOS $group detail"
done
if grep -q 'config:\.config/' "$out"; then fail "regular check printed individual IDs"; fi
test ! -e "$TEST_HOME/.local/state/dotfiles-doctor" || fail "regular check saved decisions"
if grep -q 'mac-postgres' "$out"; then fail "checked PostgreSQL without a plan"; fi
plan="$TEST_HOME/.local/state/backup-mac/postgres.json"
mkdir -p "$(dirname "$plan")"
printf '{"project":"example","service":"database","volume":"example_pg","files":["compose.yaml"]}\n' >"$plan"
chmod 600 "$plan"
if run_doctor "$out"; then fail "fresh Mac snapshot masked missing PostgreSQL backup"; fi
grep -q "no restic snapshots found for tag 'mac-postgres'" "$out" || fail "missing PostgreSQL warning"
if run_doctor "$out" FAKE_RESTIC_MODE=postgres FAKE_PG_TIME=2001-01-01T00:00:00Z; then fail "missed stale database"; fi
grep -q "mac-postgres snapshot is stale" "$out" || fail "missing PostgreSQL stale warning"
run_doctor "$out" FAKE_RESTIC_MODE=postgres || { cat "$out" >&2; fail "fresh backup pair rejected"; }
grep -q 'last mac-postgres snapshot' "$out" || fail "did not report PostgreSQL freshness"
rm "$plan"
passed=$((passed + 1))

echo "[9/18] Checking LaunchAgent stopped by a signal..."
if run_doctor "$out" FAKE_LAUNCHCTL_MODE=signaled; then fail "missed interrupted backup"; fi
grep -q 'LaunchAgent last terminating signal = Terminated: 15' "$out" || fail "signal not reported"
passed=$((passed + 1))

echo "[10/18] Checking future snapshot timestamp..."
if run_doctor "$out" FAKE_RESTIC_MODE=future; then fail "a future snapshot counted as fresh"; fi
grep -q 'mac-backup snapshot is in the future' "$out" || fail "future snapshot not reported"
passed=$((passed + 1))

echo "[11/18] Checking invalid backup age limit..."
if run_doctor "$out" FAKE_RESTIC_MODE=stale RESTIC_MAX_AGE_HOURS=nan; then fail "invalid limit hid stale backup"; fi
grep -q 'RESTIC_MAX_AGE_HOURS' "$out" || fail "missing age limit error"
passed=$((passed + 1))

echo "[12/18] inherited Git state points at a different checkout..."
git init -q "$TMP_DIR/outside"
run_doctor "$out" GIT_DIR="$TMP_DIR/outside/.git" GIT_WORK_TREE="$TMP_DIR/outside" \
  GIT_INDEX_FILE="$TMP_DIR/outside/.git/index" || fail "external Git environment redirected repository checks"
grep -q 'chezmoi: pre-push hook installed' "$out" || fail "did not verify the dotfiles hook"
passed=$((passed + 1))

echo "[13/18] unsynced agent rules..."
if run_doctor "$out" FAKE_SYNCED=false; then fail "missed Skillshare drift"; fi
grep -q 'Skillshare global sync incomplete' "$out" || fail "missing sync warning"
passed=$((passed + 1))

echo "[14/18] missing dotfiles pre-push hook..."
rm "$TEST_HOME/.local/share/chezmoi/.git/hooks/pre-push"
if run_doctor "$out"; then fail "missed missing pre-push hook"; fi
grep -q 'pre-push hook missing' "$out" || fail "missing pre-push warning"
install_test_hooks
passed=$((passed + 1))

echo "[15/18] public profile after a personal installation..."
if run_doctor "$out" FAKE_PERSONAL=false FAKE_RESTIC_MODE=auth_err FAKE_LAUNCHCTL_MODE=unloaded; then
  fail "did not detect a retained backup plist"
fi
grep -q 'public profile: personal backup' "$out" || fail "missing warning about the old backup schedule"
if grep -q 'restic backup ===' "$out"; then fail "public profile queried private backup storage"; fi
passed=$((passed + 1))

echo "[16/18] public profile without private repos, secrets or backup..."
mv "$TEST_HOME/.config/secrets" "$TMP_DIR/secrets"
mv "$TEST_HOME/.config/skillshare" "$TMP_DIR/skillshare"
mv "$TEST_HOME/Documents/notes" "$TMP_DIR/notes"
mv "$TEST_HOME/Library/LaunchAgents" "$TMP_DIR/LaunchAgents"
run_doctor "$out" FAKE_PERSONAL=false FAKE_SYNCED=false FAKE_RESTIC_MODE=auth_err FAKE_LAUNCHCTL_MODE=unloaded || {
  cat "$out" >&2
  fail "public installation reported missing private components"
}
passed=$((passed + 1))

echo "[17/18] public profile with a loaded backup job but no plist..."
if run_doctor "$out" FAKE_PERSONAL=false; then fail "missed a loaded personal backup job"; fi
grep -q 'public profile: personal backup' "$out" || fail "missing loaded job warning"
passed=$((passed + 1))

echo "[18/18] custom chezmoi source..."
mv "$TEST_HOME/.local/share/chezmoi" "$TEST_HOME/alternate source"
run_doctor "$out" FAKE_PERSONAL=false FAKE_LAUNCHCTL_MODE=unloaded FAKE_SOURCE="$TEST_HOME/alternate source" || {
  cat "$out" >&2
  fail "did not use the configured source for Brewfile, helpers and hooks"
}
passed=$((passed + 1))

test "$passed" -eq 18
echo "PASS: all $passed/18 dotfiles-doctor tests succeeded."
