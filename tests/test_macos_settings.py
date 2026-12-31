"""Use fake macOS commands. Neither writes nor restarts may reach the host."""
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/macos-settings.sh"
CACHES = (".cache/uv", ".npm/_cacache", ".bun/install/cache", "go/pkg/mod")


class MacSettingsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "new home"
        self.home.mkdir()
        tools = self.home / "bin"
        tools.mkdir()
        self.env = {"HOME": str(self.home), "PATH": f"{tools}:/usr/bin:/bin"}
        self.writes = self.home / "writes"
        self.writes.touch()
        (tools / "defaults").write_text("""#!/bin/sh
set -eu
file="$HOME/$2.$3"
case "$1" in
  read) cat "$file" ;;
  write)
    echo "$*" >> "$HOME/writes"
    case "$5" in true) echo 1;; false) echo 0;; *) echo "$5";; esac > "$file" ;;
  *) exit 2 ;;
esac
""")
        (tools / "killall").write_text('#!/bin/sh\necho "restart $1" >> "$HOME/writes"\n')
        (tools / "tmutil").write_text("""#!/bin/sh
set -eu
case "$1" in
  isexcluded)
    if [ -e "$2/excluded" ]; then echo "[Excluded]  $2"; else echo "[Included]  $2"; fi ;;
  addexclusion)
    echo "$*" >> "$HOME/writes"
    if [ -z "${NO_EFFECT:-}" ]; then touch "$2/excluded"; fi ;;
  *) exit 2 ;;
esac
""")
        for path in tools.iterdir():
            path.chmod(0o755)

    def invoke(self, mode, group, expected=0):
        result = subprocess.run(["/bin/bash", SCRIPT, mode, group], capture_output=True,
                                text=True, env=self.env, cwd=self.home, timeout=10)
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, expected, output)
        return output

    def test_check_is_read_only_and_only_changed_preferences_are_written(self):
        self.invoke("--apply", "defaults")
        self.assertIn("restart Dock", self.writes.read_text())
        self.writes.write_text("")
        (self.home / "NSGlobalDomain.AppleShowAllExtensions").unlink()
        (self.home / "com.apple.finder.ShowPathbar").write_text("0")
        report = self.invoke("--check", "defaults", 1)
        self.assertIn("AppleShowAllExtensions", report)
        self.assertIn("ShowPathbar", report)
        self.assertEqual(self.writes.read_text(), "")
        self.assertIn("Relaunch Finder", self.invoke("--apply", "defaults"))
        self.assertEqual(self.invoke("--apply", "defaults"), "")
        self.invoke("--check", "defaults")
        self.assertEqual(self.writes.read_text().splitlines(), [
            "write NSGlobalDomain AppleShowAllExtensions -bool true",
            "write com.apple.finder ShowPathbar -bool true",
        ])

    def test_only_existing_cache_directories_are_excluded_and_recreation_is_detected(self):
        self.invoke("--apply", "caches")
        for name in CACHES:
            path = self.home / name
            self.assertFalse(path.exists())
            path.mkdir(parents=True)
        (self.home / ".cache/huggingface").mkdir()
        (self.home / ".npm/_cacache/excluded").touch()
        self.invoke("--check", "caches", 1)
        self.assertFalse(self.writes.read_text())
        self.invoke("--apply", "caches")
        self.invoke("--apply", "caches")
        self.invoke("--check", "caches")
        self.assertCountEqual(self.writes.read_text().splitlines(), [
            f"addexclusion {self.home / name}" for name in CACHES if name != ".npm/_cacache"
        ])
        (self.home / ".cache/uv").rename(self.home / ".cache/old")
        (self.home / ".cache/uv").mkdir()
        self.assertIn(".cache/uv", self.invoke("--check", "caches", 1))
        self.invoke("--apply", "caches")
        self.invoke("--check", "caches")

    def test_refuses_symlinked_parent(self):
        (self.home / "private/uv").mkdir(parents=True)
        (self.home / ".cache").symlink_to(self.home / "private")
        self.assertIn("redirected", self.invoke("--apply", "caches", 1))
        self.assertFalse(self.writes.read_text())

    def test_exclusion_must_take_effect(self):
        (self.home / "go/pkg/mod").mkdir(parents=True)
        self.env["NO_EFFECT"] = "1"
        self.assertIn("Could not verify", self.invoke("--apply", "caches", 1))
