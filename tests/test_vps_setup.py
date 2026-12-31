"""Exercise the actual bootstrap with isolated profiles and no network or sudo."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "vps-setup.sh"


@unittest.skipIf(os.geteuid() == 0, "bootstrap deliberately rejects root")
class VpsSetupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.bin = self.home / "bin"
        self.bin.mkdir()
        for name in ("bash", "cat", "git", "id", "mkdir", "python3"):
            (self.bin / name).symlink_to(shutil.which(name))
        # No system PATH or credentials are inherited. Any unexpected tool will fail.
        for name in ("sudo", "apt-get", "mise", "skillshare", "chezmoi", "gh",
                     "tailscale", "t3", "agy", "codex", "opencode"):
            (self.bin / name).symlink_to("/usr/bin/true")
        (self.bin / "uname").write_text("#!/bin/sh\necho Linux\n")
        (self.bin / "uname").chmod(0o755)
        self.project = self.home / "project"
        self.project.mkdir()

    def bootstrap(self, success=True):
        result = subprocess.run(
            ["bash", SCRIPT], cwd=self.project, capture_output=True, text=True, timeout=15,
            env={"HOME": str(self.home), "PATH": str(self.bin), "GIT_CONFIG_NOSYSTEM": "1"},
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result

    def test_rerun_preserves_user_tools_and_uses_effective_login_profile(self):
        (self.home / ".profile").write_text("# original\n")
        profile = self.home / ".bash_profile"
        profile.write_text("export LOCAL=1\n")
        local = self.home / ".config/mise/conf.d/local.toml"
        local.parent.mkdir(parents=True)
        local.write_text("[tools]\ncustom = '1'\n")
        self.bootstrap()
        before = profile.read_bytes()
        self.bootstrap()
        self.assertEqual(profile.read_bytes(), before)
        self.assertIn("export LOCAL=1", profile.read_text())
        self.assertEqual(profile.read_text().count("# >>> dotfiles-vps >>>"), 1)
        self.assertEqual((self.home / ".bashrc").read_text().count("# >>> dotfiles-vps >>>"), 1)
        self.assertEqual((self.home / ".profile").read_text(), "# original\n")
        self.assertEqual(local.read_text(), "[tools]\ncustom = '1'\n")

    def test_damaged_markers_never_drop_user_lines(self):
        begin, end = "# >>> dotfiles-vps >>>\n", "# <<< dotfiles-vps <<<\n"
        profile = self.home / ".profile"
        for markers in (begin, end, end + begin, begin + begin + end):
            with self.subTest(markers=markers):
                original = markers + "export KEEP=1\n"
                profile.write_text(original)
                self.assertIn("Invalid dotfiles-vps markers", self.bootstrap(False).stderr)
                self.assertEqual(profile.read_text(), original)

    def test_linked_profile_is_not_replaced(self):
        target = self.home / "elsewhere"
        target.write_text("# local\n")
        (self.home / ".bashrc").symlink_to(target)
        self.assertIn("non-regular profile", self.bootstrap(False).stderr)
        self.assertTrue((self.home / ".bashrc").is_symlink())
        self.assertEqual(target.read_text(), "# local\n")
