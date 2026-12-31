"""Use fake macOS commands. Neither writes nor restarts may reach the host."""
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/macos-settings.sh"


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
        for path in tools.iterdir():
            path.chmod(0o755)

    def invoke(self, mode, expected=0):
        result = subprocess.run(["/bin/bash", SCRIPT, mode], capture_output=True,
                                text=True, env=self.env, cwd=self.home, timeout=10)
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, expected, output)
        return output

    def test_check_is_read_only_and_only_changed_preferences_are_written(self):
        self.invoke("--apply")
        self.assertIn("restart Dock", self.writes.read_text())
        self.writes.write_text("")
        (self.home / "NSGlobalDomain.AppleShowAllExtensions").unlink()
        (self.home / "com.apple.finder.ShowPathbar").write_text("0")
        report = self.invoke("--check", 1)
        self.assertIn("AppleShowAllExtensions", report)
        self.assertIn("ShowPathbar", report)
        self.assertEqual(self.writes.read_text(), "")
        self.assertIn("Relaunch Finder", self.invoke("--apply"))
        self.assertEqual(self.invoke("--apply"), "")
        self.invoke("--check")
        self.assertEqual(self.writes.read_text().splitlines(), [
            "write NSGlobalDomain AppleShowAllExtensions -bool true",
            "write com.apple.finder ShowPathbar -bool true",
        ])

    def test_invalid_operation_cannot_write_preferences(self):
        self.assertIn("Usage:", self.invoke("--unknown", 2))
        self.assertEqual(self.writes.read_text(), "")
