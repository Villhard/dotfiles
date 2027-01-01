"""Exercise the Mac CLI installers without network access or real user files."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/executable_setup-agent-cli.sh"
AGY_SCRIPT = SCRIPT.with_name("install-agy.sh")
BB_SCRIPT = SCRIPT.with_name("install-bb.sh")


class InstallerPlatformTest(unittest.TestCase):
    def test_non_mac_stops_before_writing_downloading_or_running_brew(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for name in ("uname", "curl", "brew"):
                command = home / name
                body = "echo Linux" if name == "uname" else 'echo called >> "$HOME/actions"'
                command.write_text("#!/bin/sh\n" + body + "\n")
                command.chmod(0o755)
            for script in (SCRIPT, AGY_SCRIPT, BB_SCRIPT):
                with self.subTest(script=script.name):
                    result = subprocess.run(
                        ["/bin/bash", script], cwd=home, capture_output=True, text=True, timeout=5,
                        env={"HOME": tmp, "PATH": tmp},
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("requires macOS", result.stderr)
                    self.assertFalse((home / "actions").exists())
                    self.assertFalse((home / ".local").exists())


class CliSetupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        (self.bin / "grep").symlink_to(shutil.which("grep"))
        (self.bin / "uname").symlink_to(shutil.which("uname"))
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


class AntigravityInstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.tools = self.home / "tools"
        self.tools.mkdir()
        for name in ("bash", "cat", "chmod", "ln", "mkdir", "mktemp", "rm", "uname"):
            (self.tools / name).symlink_to(shutil.which(name))
        self.agy = self.home / ".local/bin/agy"
        self.agy.parent.mkdir(parents=True)

    def install(self):
        return subprocess.run(
            ["/bin/bash", AGY_SCRIPT], cwd=self.home, text=True, capture_output=True, timeout=10,
            env={"HOME": str(self.home), "ZDOTDIR": str(self.home),
                 "PATH": f"{self.agy.parent}:{self.tools}"},
        )

    def test_only_installs_the_executable_and_skips_a_repeat_download(self):
        curl = self.tools / "curl"
        curl.write_text("""#!/bin/sh
cat > install.sh <<'SH'
set -eu
echo changed > "$HOME/.bashrc"
echo changed > "$ZDOTDIR/.zshrc"
mkdir -p "$XDG_CONFIG_HOME" "$HOME/.local/bin"
echo changed > "$XDG_CONFIG_HOME/installer"
printf '#!/bin/sh\\nexit 0\\n' > "$HOME/.local/bin/agy"
chmod +x "$HOME/.local/bin/agy"
SH
""")
        curl.chmod(0o755)
        alias = "alias agy='echo local'\n"
        for profile in (".bashrc", ".zshrc"):
            (self.home / profile).write_text(alias)
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        for profile in (".bashrc", ".zshrc"):
            self.assertEqual((self.home / profile).read_text(), alias)
        self.assertFalse((self.home / ".config/installer").exists())
        self.assertEqual(list(self.agy.parent.iterdir()), [self.agy])
        self.assertTrue(os.access(self.agy, os.X_OK))
        curl.unlink()
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_refuses_to_replace_a_broken_link(self):
        self.agy.symlink_to(self.home / "missing")
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Refusing to overwrite", result.stderr)
        self.assertTrue(self.agy.is_symlink())
        self.assertFalse(self.agy.exists())

    def test_refuses_to_replace_a_non_executable_on_path(self):
        self.agy.write_text("partial download")
        self.agy.chmod(0o600)
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Refusing to overwrite", result.stderr)
        self.assertEqual(self.agy.read_text(), "partial download")


class BbInstallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.apps = self.home / "Applications"
        self.tools = self.home / "tools"
        self.tools.mkdir()
        for name in ("bash", "chmod", "dirname", "head", "ln", "mkdir", "mktemp", "mv", "readlink", "rm", "uname"):
            (self.tools / name).symlink_to(shutil.which(name))
        self.bb = self.home / ".local/bin/bb"
        self.bb.parent.mkdir(parents=True)

    def install(self, version="0.52.1"):
        return subprocess.run(
            ["/bin/bash", BB_SCRIPT], cwd=self.home, text=True, capture_output=True, timeout=10,
            env={"HOME": str(self.home), "BB_APPS_DIR": str(self.apps), "BB_VERSION": version,
                 "TMPDIR": str(self.home), "PATH": f"{self.bb.parent}:{self.tools}"},
        )

    def test_installs_app_and_cli_link_and_skips_repeat_download(self):
        curl = self.tools / "curl"
        curl.write_text('#!/bin/sh\nout=""\nwhile [ $# -gt 0 ]; do\n  if [ "$1" = "-o" ]; then out="$2"; shift 2; continue; fi\n  shift\ndone\n: > "$out"\n')
        curl.chmod(0o755)
        ditto = self.tools / "ditto"
        ditto.write_text(
            '#!/bin/sh\n'
            'dest="$4"\n'
            'cli="$dest/bb.app/Contents/Resources/app.asar.unpacked/node_modules/bb-app/dist/bb.js"\n'
            'mkdir -p "$(dirname "$cli")"\n'
            'printf "#!/bin/sh\\necho 0.52.1\\n" > "$cli"\n'
            'chmod +x "$cli"\n'
        )
        ditto.chmod(0o755)
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = self.apps / "bb.app/Contents/Resources/app.asar.unpacked/node_modules/bb-app/dist/bb.js"
        self.assertTrue(self.bb.is_symlink())
        self.assertEqual(Path(os.readlink(self.bb)), expected)
        self.assertTrue(os.access(self.bb, os.X_OK))
        curl.unlink()
        ditto.unlink()
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_refuses_to_replace_existing_link_or_file(self):
        self.bb.symlink_to(self.home / "missing")
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Refusing to overwrite", result.stderr)
        self.assertTrue(self.bb.is_symlink())
        self.assertFalse(self.bb.exists())
