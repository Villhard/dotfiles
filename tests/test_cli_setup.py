"""The standalone Mac installer must never update unrelated Homebrew tools."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/executable_setup-agent-cli.sh"


class CliSetupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        (self.bin / "grep").symlink_to(shutil.which("grep"))
        tools = "rg fd eza bat jq yq fzf delta sd tree git gh glab just mise direnv"
        for cmd in tools.split():
            (self.bin / cmd).symlink_to("/usr/bin/true")
        brew = self.bin / "brew"
        brew.write_text("""#!/bin/sh
echo "$*" >> "$HOME/actions"
case "$*" in
    'list --formula -1') printf '%s\\n' ripgrep fd unrelated ;;
    'outdated --formula --quiet') printf '%s\\n' ripgrep jq unrelated ;;
    update|'upgrade --formula ripgrep') exit 0 ;;
    'install --formula git-delta') /bin/ln -s /usr/bin/true "$HOME/bin/delta" ;;
    *) exit 2 ;;
esac
""")
        brew.chmod(0o755)

    def run_setup(self, *args):
        subprocess.run(["/bin/bash", SCRIPT, *args], check=True, capture_output=True, timeout=15,
                       env={"HOME": str(self.home), "PATH": str(self.bin)})
        return (self.home / "actions").read_text().splitlines()

    def test_existing_tools_only_require_local_inventory(self):
        self.assertEqual(self.run_setup(), ["list --formula -1"])

    def test_install_missing_command_under_its_formula_name(self):
        (self.bin / "delta").unlink()
        self.assertEqual(self.run_setup(), ["list --formula -1", "install --formula git-delta"])

    def test_update_skips_current_external_and_unrelated_tools(self):
        calls = self.run_setup("--upgrade")
        self.assertEqual([c for c in calls if c.startswith("upgrade ")], ["upgrade --formula ripgrep"])
