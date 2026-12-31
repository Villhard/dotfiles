import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
DOCTOR = ROOT / "private_dot_local/bin/executable_dotfiles-doctor"


class CoverageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.state = self.home / ".local/state/dotfiles-doctor/decisions.json"
        self.bin = self.home / ".local/bin"
        self.bin.mkdir(parents=True)
        self.env = dict(os.environ, HOME=str(self.home), PATH=f"{self.bin}:{os.environ['PATH']}")
        scripts = self.home / ".local/share/chezmoi/scripts"
        scripts.mkdir(parents=True)
        shutil.copy(ROOT / "scripts/dotfiles-coverage.py", scripts)
        shutil.copy(ROOT / "private_dot_local/bin/executable_backup-mac", self.bin / "backup-mac")
        (self.bin / "chezmoi").write_text("""#!/bin/sh
if [ "$1" = source-path ]; then echo "$HOME/.local/share/chezmoi"; exit 0; fi
test "$1" = managed || exit 1
echo .config/editor/config.toml
echo .config/nvim
""")
        (self.bin / "brew").write_text("""#!/bin/sh
case "$*" in
    'list --formula --installed-on-request') printf 'foo\\nextra\\n' ;;
    'list --cask') printf 'my-client\\nother\\n' ;;
    'bundle list --formula --file='*) echo someone/tap/foo ;;
    'bundle list --cask --file='*) echo my-client ;;
    '--caskroom') echo "$HOME/Caskroom" ;;
    *) exit 1 ;;
esac
""")
        for script in self.bin.iterdir():
            script.chmod(0o755)
        for folder in (".config/new tool", ".config/secrets", ".config/nvim", ".config/editor",
                       ".config/ting", ".config/rclone", ".config/myrepo/.git",
                       "Library/Application Support/Cache", "Library/Application Support/My App"):
            (self.home / folder).mkdir(parents=True)
        (self.home / ".config/ting/config.json").touch()
        (self.home / ".config/new tool/config.toml").touch()
        (self.home / ".config/rclone/rclone.conf").touch()
        (self.home / ".config/link").symlink_to(self.home / ".config/new tool")
        (self.home / "Library/Application Support/Cache/cache.db").touch()
        (self.home / "Library/Application Support/My App/settings.json").write_text("never print this")

    def doctor(self, *args, ok=True):
        result = subprocess.run(["bash", DOCTOR, *args], env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode == 0, ok, result.stderr + result.stdout)
        return result.stdout if ok else result.stderr

    def test_only_requested_formulae_and_no_duplicate_cask_apps(self):
        for name in ("Applications/My Client.app", "Applications/Other Bundle.app",
                     "Applications/Unlisted Tool.app", "Caskroom/other/1/Other Bundle.app"):
            (self.home / name).mkdir(parents=True)
        formulas = self.doctor("--review", "brew")
        self.assertIn("brew:extra", formulas)
        self.assertNotIn("brew:foo", formulas)
        self.assertNotIn("cask:", formulas)
        casks = self.doctor("--review", "cask")
        self.assertIn("cask:other", casks)
        self.assertNotIn("cask:my-client", casks)
        apps = self.doctor("--review", "app")
        self.assertIn("app:~/Applications/Unlisted Tool.app", apps)
        self.assertNotIn("My Client.app", apps)
        self.assertNotIn("Other Bundle.app", apps)

    def test_t3cursor_is_covered_only_while_the_build_inputs_are_managed(self):
        (self.home / "Applications/T3Cursor.app").mkdir(parents=True)
        with (self.bin / "chezmoi").open("a") as f:
            f.write("echo .local/bin/t3cursor\necho 'Library/Application Support/T3Cursor/manage.sh'\n")
        self.assertIn("app:~/Applications/T3Cursor.app", self.doctor("--review", "app"))
        with (self.bin / "chezmoi").open("a") as f:
            f.write("echo 'Library/Application Support/T3Cursor/T3Cursor.swift'\n")
        self.assertNotIn("T3Cursor.app", self.doctor("--review", "app"))

    def test_generated_and_empty_folders_are_rechecked_when_new_files_appear(self):
        empty = self.home / ".config/empty"
        empty.mkdir()
        (empty / ".DS_Store").touch()
        colab = self.home / ".config/colab-cli"
        (colab / "history").mkdir(parents=True)
        for name in ("sessions.json", "settings.json", "settings.json.lock", "sessions.json.lock", "colab.log"):
            (colab / name).touch()
        self.assertIn("3 new, 0 pending", self.doctor("--review", "config"))
        (colab / "custom.json").touch()
        (empty / "keybindings.yml").touch()
        report = self.doctor("--review", "config")
        self.assertIn("config:.config/empty", report)
        self.assertIn("config:.config/colab-cli", report)
        self.assertFalse(self.state.exists())

    def test_only_uncovered_settings_and_no_contents(self):
        output = self.doctor("--review", "config")
        self.assertIn("3 new, 0 pending", output)
        self.assertIn("backup  'config:.config/new tool'", output)
        self.assertIn("ignore  config:.config/rclone", output)
        self.assertIn("config:Library/Application Support/My App", output)
        self.assertNotIn("never print this", output)
        self.assertFalse(self.state.parent.exists())

    def test_application_support_is_distinct_from_an_older_xdg_backup_path(self):
        names = {"lazysql": "config.toml", "slumber": "config.yml", "vi-mongo": "keybindings.yaml"}
        for app, filename in names.items():
            (self.home / ".config" / app).mkdir()
            current = self.home / "Library/Application Support" / app
            current.mkdir()
            (current / filename).write_text("private fixture")
        report = self.doctor("--review", "config")
        for app in names:
            self.assertNotIn(f"config:.config/{app}", report)
            self.assertIn(f"backup  'config:Library/Application Support/{app}'", report)
        self.assertNotIn("private fixture", report)
        self.assertFalse(self.state.exists())

    def test_accepted_decisions_are_local_reversible_and_never_implemented_implicitly(self):
        app = "config:Library/Application Support/My App"
        tool = "config:.config/new tool"
        self.doctor("--remember", "backup", app)
        self.doctor("--remember", "ignore", tool, "config:.config/rclone")
        self.doctor("--remember", "git", "brew:extra")
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.state.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(json.loads(self.state.read_text())[app], "backup")
        self.assertIn(tool, self.doctor("--decisions"))
        output = self.doctor("--review", "config")
        self.assertIn("0 new, 1 pending", output)
        self.assertNotIn(tool, output)
        self.assertIn("0 new, 1 pending", self.doctor("--review", "brew"))
        self.doctor("--forget", tool, tool)
        self.assertIn("1 new, 1 pending", self.doctor("--review", "config"))
        with (self.bin / "chezmoi").open("a") as f:
            f.write("echo 'Library/Application Support/My App/settings.json'\n")
        self.assertIn("1 new, 1 pending", self.doctor("--review", "config"))
        with (self.bin / "backup-mac").open("w") as f:
            f.write('#!/bin/sh\necho "$HOME/Library/Application Support/My App/settings.json"\n'
                    'echo "$HOME/.config/ting/config.json"\n')
        self.assertIn("1 new, 0 pending", self.doctor("--review", "config"))
        self.assertFalse((self.home / ".cache").exists())

    def test_invalid_input_never_overwrites_decisions(self):
        self.doctor("--remember", "ignore", "brew:extra", "brew:unknown", ok=False)
        self.doctor("--remember", "backup", "brew:extra", ok=False)
        self.doctor("--forget", ok=False)
        self.assertFalse(self.state.exists())
        self.state.parent.mkdir(parents=True)
        self.state.write_text("invalid")
        self.doctor("--remember", "ignore", "brew:extra", ok=False)
        self.assertEqual(self.state.read_text(), "invalid")
        self.state.unlink()
        self.state.symlink_to(self.home / "other.json")
        self.doctor("--remember", "ignore", "brew:extra", ok=False)
        self.assertFalse((self.home / "other.json").exists())

    def test_sessions_scanning_the_same_initial_state_keep_both_decisions(self):
        (self.bin / "brew").write_text("""#!/bin/sh
if [ "$1" = list ]; then
    echo ready >&2
    read -r gate
    printf '%s\\n' a b
fi
""")
        # Both sessions load the old decisions before either can finish its scan.
        sessions = [subprocess.Popen(
            ["bash", DOCTOR, "--remember", "ignore", key], env=self.env, text=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ) for key in ("brew:a", "brew:b")]
        try:
            for proc in sessions:
                self.assertTrue(select.select([proc.stderr], [], [], 5)[0])
                self.assertEqual(proc.stderr.readline().strip(), "ready")
            for proc in sessions:
                _, err = proc.communicate("go\n", timeout=5)
                self.assertEqual(proc.returncode, 0, err)
        finally:
            for proc in sessions:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate()
        self.assertEqual(json.loads(self.state.read_text()), {"brew:a": "ignore", "brew:b": "ignore"})

    def test_broken_inventory_is_an_error(self):
        (self.bin / "brew").write_text("#!/bin/sh\nexit 42\n")
        self.doctor("--review", ok=False)
        self.assertIn("3 new", self.doctor("--review", "config"))
        self.assertFalse(self.state.exists())
        self.doctor("--remember", "ignore", "config:.config/rclone")

    def test_denied_folder_reports_incomplete_review_and_preserves_other_findings(self):
        locked = self.home / "Library/Application Support/Locked"
        locked.mkdir(mode=0o000)
        try:
            if os.access(locked, os.R_OK):
                self.skipTest("this user can read directories with mode 000")
            result = subprocess.run(["bash", DOCTOR, "--review", "config"], env=self.env,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("incomplete review", result.stderr)
            self.assertIn("Locked", result.stderr)
            self.assertIn("config:.config/new tool", result.stdout)
            self.assertIn("config:Library/Application Support/My App", result.stdout)
            self.assertFalse(self.state.exists())
            self.doctor("--remember", "ignore", "config:.config/new tool")
            self.assertIn("config:.config/new tool", self.doctor("--decisions"))
        finally:
            locked.chmod(0o700)

    def test_backup_paths_do_not_require_restic_or_credentials(self):
        env = dict(self.env, PATH="/usr/bin:/bin", RESTIC_PASSWORD_FILE=str(self.home / "missing"))
        paths = subprocess.check_output([self.bin / "backup-mac", "paths"], env=env, text=True).splitlines()
        for item in (".config/ting/micro", ".config/colab-llm/catalog.json", ".t3/userdata/statev2.sqlite",
                     "Library/Application Support/com.pais.handy/history.db"):
            self.assertIn(str(self.home / item), paths)
        dictator = self.home / "Library/Application Support/AgentHarness"
        self.assertEqual([p for p in paths if Path(p).is_relative_to(dictator)],
                         [str(dictator / "dictation.json")])
        self.assertFalse((self.home / ".cache").exists())

    def test_dictator_rejects_replaced_file_before_running_restic(self):
        stub = self.bin / "restic"
        stub.write_text('#!/bin/sh\ntouch "$HOME/restic-called"\n')
        stub.chmod(0o755)
        pw = self.home / "fixture"
        pw.touch()
        env = dict(self.env, RESTIC_REPOSITORY=str(self.home / "test-repo"), RESTIC_PASSWORD_FILE=str(pw))
        target = self.home / "Library/Application Support/AgentHarness/dictation.json"
        target.parent.mkdir()
        for kind in ("directory", "symlink", "linked parent"):
            with self.subTest(kind=kind):
                if kind == "directory":
                    target.mkdir()
                elif kind == "symlink":
                    target.rmdir()
                    target.symlink_to(target.parent / "recipes.json")
                else:
                    target.unlink()
                    target.parent.rmdir()
                    target.parent.symlink_to(self.home)
                result = subprocess.run([self.bin / "backup-mac", "run"], env=env, text=True, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("regular Dictator settings file", result.stderr)
                self.assertFalse((self.home / "restic-called").exists())
