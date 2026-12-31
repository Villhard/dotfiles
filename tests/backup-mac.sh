#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKUP_MAC="${BACKUP_MAC:-$SCRIPT_DIR/../private_dot_local/bin/executable_backup-mac}"

if [[ ! -f "$BACKUP_MAC" ]]; then
  echo "FAIL: backup-mac script not found at $BACKUP_MAC" >&2
  exit 1
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf -- "$TMP_DIR"' EXIT

TEST_HOME="$TMP_DIR/home"
mkdir -p "$TEST_HOME/.t3/userdata" "$TEST_HOME/Library/Application Support/com.pais.handy" "$TEST_HOME/.cache"

export RESTIC_REPOSITORY="$TMP_DIR/repo"
export RESTIC_PASSWORD_FILE="$TMP_DIR/restic_password"
printf 'test-only-restic-passphrase\n' > "$RESTIC_PASSWORD_FILE"
chmod 600 "$RESTIC_PASSWORD_FILE"

T3_DB="$TEST_HOME/.t3/userdata/statev2.sqlite"
HANDY_DB="$TEST_HOME/Library/Application Support/com.pais.handy/history.db"

sqlite3 "$T3_DB" "CREATE TABLE items (id INTEGER PRIMARY KEY, val TEXT); INSERT INTO items (val) VALUES ('t3-ok');"
sqlite3 "$HANDY_DB" "CREATE TABLE history (id INTEGER PRIMARY KEY, text TEXT); INSERT INTO history (text) VALUES ('handy-ok');"
T3_DIR="$TEST_HOME/.t3/userdata"
mkdir -p "$T3_DIR/secrets" "$T3_DIR/logs" "$T3_DIR/attachments" "$T3_DIR/server-browser"
for file in server-owner.sqlite server-owner.sqlite-journal server-runtime.json shell-environment-cache.json \
            secrets/session logs/run server-browser/cache usage-scan-cache-v1.json; do
  printf 'temporary\n' > "$T3_DIR/$file"
done
printf '{"test":true}\n' > "$T3_DIR/settings.json"
printf 'attachment\n' > "$T3_DIR/attachments/fixture.txt"
mkdir -p "$TEST_HOME/.config/ting/micro" "$TEST_HOME/.config/colab-llm"
printf '{"version":1}\n' > "$TEST_HOME/.config/ting/config.json"
printf 'name: test\n' > "$TEST_HOME/.config/ting/micro/fixture.yaml"
printf '{"models":[]}\n' > "$TEST_HOME/.config/colab-llm/catalog.json"
touch "$TEST_HOME/.config/ting/scratchpad.md" "$TEST_HOME/.config/ting/micro-errors.log"
touch "$TEST_HOME/.config/colab-llm/profile" "$TEST_HOME/.config/colab-llm/model"
DICTATOR="$TEST_HOME/Library/Application Support/AgentHarness"
mkdir -p "$DICTATOR"
printf '{"sounds":false}\n' > "$DICTATOR/dictation.json"
chmod 600 "$DICTATOR/dictation.json"
touch "$DICTATOR"/{config,recipes,memory,sessions,telegram-bot}.json

snapshot_count() {
  restic snapshots --json | python3 -c "import json, sys; data = json.load(sys.stdin); print(len(data) if data else 0)"
}

assert_no_staging_left() {
  local leftover
  leftover="$(find "$TEST_HOME/.cache" -maxdepth 1 -name 'restic-staging*' -print)"
  if [[ -n "$leftover" ]]; then
    echo "FAIL: unexpected staging directories left behind: $leftover" >&2
    exit 1
  fi
}

echo "[setup] Initializing local restic repo..."
HOME="$TEST_HOME" bash "$BACKUP_MAC" init >/dev/null

echo "[1/7] Testing 'backup-mac snapshots' does not create or delete staging..."
SENTINEL_FIXED="$TEST_HOME/.cache/restic-staging"
SENTINEL_RAND="$TEST_HOME/.cache/restic-staging.sentinel"
mkdir -p "$SENTINEL_FIXED" "$SENTINEL_RAND"
printf 'keep-me\n' > "$SENTINEL_RAND/marker"
HOME="$TEST_HOME" bash "$BACKUP_MAC" snapshots >/dev/null
if [[ ! -d "$SENTINEL_FIXED" || ! -f "$SENTINEL_RAND/marker" ]]; then
  echo "FAIL: snapshots deleted existing staging directory" >&2
  exit 1
fi
EXTRA_STAGING="$(find "$TEST_HOME/.cache" -maxdepth 1 -name 'restic-staging*' ! -name 'restic-staging' ! -name 'restic-staging.sentinel' -print)"
if [[ -n "$EXTRA_STAGING" ]]; then
  echo "FAIL: snapshots created staging directory: $EXTRA_STAGING" >&2
  exit 1
fi
rm -rf -- "$SENTINEL_FIXED" "$SENTINEL_RAND"

echo "[2/7] Testing two 'backup-mac run' invocations use distinct staging dirs and clean up..."
HOME="$TEST_HOME" bash "$BACKUP_MAC" run >/dev/null
assert_no_staging_left
HOME="$TEST_HOME" bash "$BACKUP_MAC" run >/dev/null
assert_no_staging_left

restic snapshots --json | python3 -c '
import json, os, sys
snaps = json.load(sys.stdin)
assert len(snaps) == 2, f"expected 2 snapshots, got {len(snaps)}"
staging_paths = []
for s in snaps:
    sid = s.get("short_id")
    matches = [p for p in s.get("paths", []) if os.path.basename(p).startswith("restic-staging.")]
    assert len(matches) == 1, f"expected 1 staging path in snapshot {sid}, got {matches}"
    staging_paths.append(matches[0])
assert staging_paths[0] != staging_paths[1], f"expected distinct staging dirs, got {staging_paths}"
'

echo "[3/7] Testing missing sqlite3 fails with non-zero exit code..."
NO_SQLITE_BIN="$TMP_DIR/no-sqlite-bin"
mkdir -p "$NO_SQLITE_BIN"
for tool in bash restic mktemp mkdir rm chmod hostname; do
  tool_path="$(command -v "$tool")"
  ln -s "$tool_path" "$NO_SQLITE_BIN/$tool"
done

if HOME="$TEST_HOME" PATH="$NO_SQLITE_BIN" bash "$BACKUP_MAC" run >/dev/null 2>&1; then
  echo "FAIL: backup-mac run succeeded without sqlite3" >&2
  exit 1
fi
assert_no_staging_left
if [[ "$(snapshot_count)" -ne 2 ]]; then
  echo "FAIL: snapshot count changed when sqlite3 was missing" >&2
  exit 1
fi

echo "[4/7] Testing corrupt SQLite database aborts before restic..."
cp "$T3_DB" "$TMP_DIR/t3-backup.sqlite"
printf 'corrupt-not-sqlite-header\n' > "$T3_DB"
if HOME="$TEST_HOME" bash "$BACKUP_MAC" run >/dev/null 2>&1; then
  echo "FAIL: backup-mac run succeeded with corrupt SQLite DB" >&2
  exit 1
fi
assert_no_staging_left
if [[ "$(snapshot_count)" -ne 2 ]]; then
  echo "FAIL: restic ran despite corrupt SQLite DB (snapshot count=$(snapshot_count))" >&2
  exit 1
fi
mv "$TMP_DIR/t3-backup.sqlite" "$T3_DB"

echo "[5/7] Testing restore integrity and restic forget grouping..."
RESTORE_DIR="$TMP_DIR/restore"
mkdir -p "$RESTORE_DIR"
restic restore latest --verify --target "$RESTORE_DIR" >/dev/null

RESTORED_SETTINGS="$(find "$RESTORE_DIR" -path '*/.t3/userdata/settings.json' -print -quit)"
test -n "$RESTORED_SETTINGS"
RESTORED_USERDATA="$(dirname "$RESTORED_SETTINGS")"
cmp "$T3_DIR/settings.json" "$RESTORED_SETTINGS"
cmp "$T3_DIR/attachments/fixture.txt" "$RESTORED_USERDATA/attachments/fixture.txt"
RESTORED_CONFIG="$RESTORED_USERDATA/../../.config"
for file in ting/config.json ting/micro/fixture.yaml colab-llm/catalog.json; do
  cmp "$TEST_HOME/.config/$file" "$RESTORED_CONFIG/$file"
done
for file in ting/scratchpad.md ting/micro-errors.log colab-llm/profile colab-llm/model; do
  test ! -e "$RESTORED_CONFIG/$file" || { echo "FAIL: restored $file" >&2; exit 1; }
done
RESTORED_DICTATOR="$RESTORED_USERDATA/../../Library/Application Support/AgentHarness"
cmp "$DICTATOR/dictation.json" "$RESTORED_DICTATOR/dictation.json"
test "$(find "$RESTORED_DICTATOR" -mindepth 1 -maxdepth 1 -print)" = "$RESTORED_DICTATOR/dictation.json"
for file in statev2.sqlite statev2.sqlite-wal statev2.sqlite-shm server-owner.sqlite server-owner.sqlite-journal \
            server-runtime.json shell-environment-cache.json secrets logs server-browser usage-scan-cache-v1.json; do
  if [[ -e "$RESTORED_USERDATA/$file" ]]; then
    echo "FAIL: restored non-portable T3 state: $file" >&2
    exit 1
  fi
done

RESTORED_T3="$(find "$RESTORE_DIR" -name 't3-statev2.sqlite' -print -quit)"
RESTORED_HANDY="$(find "$RESTORE_DIR" -name 'handy-history.db' -print -quit)"

if [[ -z "$RESTORED_T3" || -z "$RESTORED_HANDY" ]]; then
  echo "FAIL: restored SQLite databases not found (t3=$RESTORED_T3, handy=$RESTORED_HANDY)" >&2
  exit 1
fi

T3_CHECK="$(sqlite3 -readonly "$RESTORED_T3" 'PRAGMA integrity_check;')"
HANDY_CHECK="$(sqlite3 -readonly "$RESTORED_HANDY" 'PRAGMA integrity_check;')"
if [[ "$T3_CHECK" != "ok" || "$HANDY_CHECK" != "ok" ]]; then
  echo "FAIL: restored integrity check failed (t3=$T3_CHECK, handy=$HANDY_CHECK)" >&2
  exit 1
fi

T3_VAL="$(sqlite3 -readonly "$RESTORED_T3" 'SELECT val FROM items;')"
HANDY_VAL="$(sqlite3 -readonly "$RESTORED_HANDY" 'SELECT text FROM history;')"
if [[ "$T3_VAL" != "t3-ok" || "$HANDY_VAL" != "handy-ok" ]]; then
  echo "FAIL: restored data mismatch (t3=$T3_VAL, handy=$HANDY_VAL)" >&2
  exit 1
fi

restic forget \
  --tag mac-backup \
  --host "$(hostname)" \
  --group-by host,tags \
  --keep-last 1 \
  --dry-run \
  --json | python3 -c '
import json, sys
groups = json.load(sys.stdin)
assert len(groups) == 1, f"expected 1 forget group, got {len(groups)}"
kept = groups[0].get("keep") or []
removed = groups[0].get("remove") or []
assert len(kept) == 1 and len(removed) == 1, f"expected keep=1 remove=1, got keep={len(kept)} remove={len(removed)}"
'

echo "[6/7] Testing optional PostgreSQL snapshots and failed staging..."
mkdir -p "$TEST_HOME/.local/state/backup-mac" "$TEST_HOME/bin" "$TEST_HOME/scripts"
touch "$TEST_HOME/.local/state/backup-mac/postgres.json"
cat > "$TEST_HOME/bin/chezmoi" <<'SH'
#!/bin/sh
test "$1" = source-path && echo "$HOME"
SH
chmod 755 "$TEST_HOME/bin/chezmoi"
cat > "$TEST_HOME/scripts/backup-postgres.py" <<'PY'
import os, sys
from pathlib import Path
assert sys.argv[2] == "--stage"
dest = Path(sys.argv[3]) / "example"
dest.mkdir()
(dest / "database.dump").write_text("fixture")
if os.getenv("FAIL_STAGE"):
    sys.exit(1)
PY
export PATH="$TEST_HOME/bin:$PATH"
HOME="$TEST_HOME" bash "$BACKUP_MAC" postgres >/dev/null
assert_no_staging_left
test "$(snapshot_count)" -eq 3
restic restore latest --tag mac-postgres --verify --target "$TMP_DIR/pg" >/dev/null
test "$(cat "$TMP_DIR/pg/example/database.dump")" = fixture
restic snapshots --json >"$TMP_DIR/before-failure.json"
if HOME="$TEST_HOME" FAIL_STAGE=1 bash "$BACKUP_MAC" run >"$TMP_DIR/failed" 2>&1; then
  echo "FAIL: PostgreSQL staging failure was ignored" >&2
  exit 1
fi
grep -q 'Mac snapshot saved' "$TMP_DIR/failed"
assert_no_staging_left
restic snapshots --json | python3 -c '
import json, sys
with open(sys.argv[1]) as f:
    before = json.load(f)
after = json.load(sys.stdin)
def ids(snaps, tag):
    return {s["id"] for s in snaps if s["tags"] == [tag]}
assert ids(after, "mac-backup") - ids(before, "mac-backup"), "no new Mac snapshot"
assert ids(before, "mac-postgres") == ids(after, "mac-postgres"), "database snapshots changed"
' "$TMP_DIR/before-failure.json"
echo "[7/7] Testing a scheduled run with both snapshot groups..."
restic snapshots --json >"$TMP_DIR/before-success.json"
HOME="$TEST_HOME" bash "$BACKUP_MAC" run >/dev/null
assert_no_staging_left
restic snapshots --json --host "$(hostname)" --tag mac-backup --tag mac-postgres \
  --group-by host,tags --latest 1 | python3 -c '
import json, sys
with open(sys.argv[1]) as f:
    old_ids = {snap["id"] for snap in json.load(f)}
groups = json.load(sys.stdin)
assert {tuple(group["group_key"]["tags"]) for group in groups} == {("mac-backup",), ("mac-postgres",)}
for group in groups:
    snap, = group["snapshots"]
    assert snap["id"] not in old_ids, "expected new snapshot in each group"
' "$TMP_DIR/before-success.json"
restic restore latest --tag mac-postgres --verify --target "$TMP_DIR/scheduled" >/dev/null
test "$(cat "$TMP_DIR/scheduled/example/database.dump")" = fixture
restic ls latest --tag mac-backup >"$TMP_DIR/mac.list"
if grep -q '/database.dump$' "$TMP_DIR/mac.list"; then
  echo "FAIL: a database dump reached the ordinary Mac backup" >&2
  exit 1
fi
echo "PASS: all 7 backup-mac regression tests succeeded."
