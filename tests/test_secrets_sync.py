import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "private_dot_local/bin/executable_secrets-sync"


class SecretsSyncTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.directory = self.home / ".config/secrets"
        self.manifest = self.directory / ".managed-keys.json"
        bw = self.home / "bw"
        bw.write_text("""#!/bin/sh
case "$1" in
  sync) if [ "$SYNC_STATUS" != 0 ]; then printf '%s' "$ITEMS" >&2; fi; exit "$SYNC_STATUS" ;;
  list) printf '%s' "$ITEMS" ;;
  *) exit 2 ;;
esac
""")
        bw.chmod(0o700)

    def sync(self, fields, *, fail=False, sync_status=0):
        item = {"name": "fixture", "fields": [
            {"name": k, "value": v} for k, v in fields.items()
        ]}
        result = subprocess.run(
            [sys.executable, "-B", SCRIPT, "--item", "fixture"],
            env=dict(HOME=str(self.home), PATH=str(self.home), BW_SESSION="fake",
                     ITEMS=json.dumps([item]), SYNC_STATUS=str(sync_status)),
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, int(fail), result.stderr)
        return result

    def snapshot(self):
        return {p.name: (p.stat().st_ino, p.read_bytes()) for p in self.directory.iterdir()}

    def test_retired_password_is_neither_exported_nor_written(self):
        self.directory.mkdir(parents=True)
        old = self.directory / "restic_password"
        old.write_text("obsolete")
        self.manifest.write_text('["restic_password"]')
        self.sync({"RESTIC_PASSWORD": "fake pass", "OTHER": "a b"})
        self.assertFalse(old.exists())
        env = (self.directory / "env").read_text()
        self.assertNotIn("RESTIC_PASSWORD", env)
        self.assertNotIn("fake pass", env)
        self.assertIn("export OTHER='a b'", env)
        self.assertEqual(json.loads(self.manifest.read_text()), ["other"])
        self.assertEqual(stat.S_IMODE(self.directory.stat().st_mode), 0o700)
        for path in self.directory.iterdir():
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_retired_field_alone_cannot_clear_current_credentials(self):
        self.sync({"OTHER": "existing"})
        before = self.snapshot()
        self.sync({"restic_password": "obsolete"}, fail=True)
        self.assertEqual(self.snapshot(), before)

    def test_invalid_fields_preserve_files(self):
        self.sync({"OLD": "before"})
        before = self.snapshot()
        for fields in [{}, {"KEY": "a", "key": "b"},
                       {"FIELD": None}, *({k: "a"} for k in (
                           "ENV", "env", "eNv", ".managed-keys.json", "bad-key", "X\n", "9KEY"
                       ))]:
            with self.subTest(fields=fields):
                self.sync({"NEW": "after", **fields} if fields else {}, fail=True)
                self.assertEqual(self.snapshot(), before)

    def test_removal_preserves_unknown_files_and_symlinks(self):
        self.directory.mkdir(parents=True)
        other = self.directory / "unmanaged"
        other.write_text("keep")
        self.sync({"OLD": "a", "LINK": "b"})
        link = self.directory / "link"
        link.unlink()
        link.symlink_to(other)
        self.sync({"NEW": "c"})
        self.assertFalse((self.directory / "old").exists())
        self.assertTrue(link.is_symlink())
        self.assertEqual(other.read_text(), "keep")
        self.assertEqual(json.loads(self.manifest.read_text()), ["new"])

    def test_reject_unsafe_manifest(self):
        self.sync({"OLD": "before"})
        for name in ("../outside", "/absolute", "env", "..", ".managed-keys.json"):
            self.manifest.write_text(json.dumps([name]))
            before = self.snapshot()
            self.sync({"NEW": "after"}, fail=True)
            self.assertEqual(self.snapshot(), before)

    def test_failed_sync_preserves_files(self):
        self.sync({"OLD": "before"})
        before = self.snapshot()
        result = self.sync({"NEW": "private-fixture"}, sync_status=1, fail=True)
        self.assertNotIn("private-fixture", result.stdout + result.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_conflicting_path_aborts_before_any_write(self):
        self.sync({"OLD": "before"})
        other = self.home / "other"
        other.write_text("untouched")
        for path in (self.directory / "new", self.directory / "env"):
            with self.subTest(path=path):
                path.unlink(missing_ok=True)
                path.symlink_to(other)
                before = self.snapshot()
                self.sync({"NEW": "after"}, fail=True)
                self.assertEqual(self.snapshot(), before)
                self.assertTrue(path.is_symlink())
                path.unlink()
        (self.directory / "new").mkdir()
        self.sync({"NEW": "after"}, fail=True)
        self.assertFalse((self.directory / "env").exists())
        self.assertEqual((self.directory / "old").read_text(), "before")

    def test_linked_directory_is_never_used_for_secrets(self):
        elsewhere = self.home / "shared"
        elsewhere.mkdir(mode=0o755)
        self.directory.parent.mkdir(parents=True)
        self.directory.symlink_to(elsewhere)
        self.sync({"NEW": "after"}, fail=True)
        self.assertEqual(list(elsewhere.iterdir()), [])
