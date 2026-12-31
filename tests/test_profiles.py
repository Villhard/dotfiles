"""Use real chezmoi and local-only Git remotes. Never open the user's vault."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import unittest


ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP = "run_once_before_15-notes.sh"


class ProfileTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.home = base / "home"
        self.home.mkdir()
        self.vault = self.home / "Documents/notes"
        self.source = base / "dotfiles"
        self.notes = base / "notes"
        self.env = dict(os.environ, HOME=str(self.home), GIT_CONFIG_GLOBAL=str(base / "gitconfig"),
                        GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0")
        for name in ("CI", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
            self.env.pop(name, None)
        self.cmd("git", "config", "--global", "user.name", "Test")
        self.cmd("git", "config", "--global", "user.email", "test@example.com")
        for folder, url in ((self.source, "https://github.com/Villhard/dotfiles.git"),
                            (self.notes, "git@github.com:Villhard/notes.git")):
            self.cmd("git", "init", "-q", folder)
            self.cmd("git", "config", "--global", f"url.{folder.as_uri()}.insteadOf", url)
        (self.notes / "home.md").write_text("initial")
        self.commit(self.notes)
        for name in (".chezmoi.toml.tmpl", ".chezmoiignore.tmpl", BOOTSTRAP, "run_after_20-mono-theme.sh"):
            shutil.copy(ROOT / name, self.source)
        # Refuse both reading and writing the vault when chezmoi invokes Mono.
        mono = self.home / ".config/mono-theme/mono.py"
        mono.parent.mkdir(parents=True)
        mono.write_text("import sys\nassert '--skip-vault' in sys.argv\n"
                        "sys.exit(1 if '--check' in sys.argv else 0)\n")

    def cmd(self, *args):
        result = subprocess.run(args, cwd=self.home, env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, f"{args}: {result.stderr} {result.stdout}")
        return result.stdout.splitlines()

    def commit(self, repo):
        self.cmd("git", "-C", repo, "add", "-f", "-A")
        self.cmd("git", "-C", repo, "commit", "-qm", "test")

    def chezmoi(self, command, *args, os_name="darwin", personal=True, ci=False):
        data = {"chezmoi": {"os": os_name}, "personal": personal, "ci": ci}
        return self.cmd("chezmoi", command, "--no-tty", "--override-data", json.dumps(data), *args)

    def install(self):
        self.commit(self.source)
        self.chezmoi("init", "--apply", "--promptBool",
                     "Clone personal private repos (agent-harness, notes)=true", "Villhard/dotfiles")

    def test_only_personal_mac_bootstraps_and_never_uses_an_external(self):
        for system, personal, ci in (("darwin", True, False), ("darwin", False, False),
                                     ("darwin", True, True), ("linux", True, False)):
            profile = dict(os_name=system, personal=personal, ci=ci)
            scripts = self.chezmoi("managed", "--include=scripts", "--source", ROOT, **profile)
            self.assertEqual("15-notes.sh" in scripts, system == "darwin" and personal and not ci)
            self.assertEqual("41-time-machine.sh" in scripts, system == "darwin" and personal and not ci)
            self.assertEqual("40-macos-defaults.sh" in scripts, system == "darwin")
            externals = self.chezmoi("managed", "--include=externals", "--source", ROOT, **profile)
            self.assertNotIn("Documents/notes", externals)
            self.assertIn(".config/mono-theme", externals)

    def test_notes_search_only_on_personal_mac(self):
        for system, personal, ci in (("darwin", True, False), ("darwin", False, False),
                                     ("darwin", True, True), ("linux", True, False)):
            expected = system == "darwin" and personal and not ci
            profile = dict(os_name=system, personal=personal, ci=ci)
            files = self.chezmoi("managed", "--include=files", "--source", ROOT, **profile)
            self.assertEqual(".local/bin/search_notes" in files, expected)
            config = self.home / ".config/opencode/opencode.jsonc"
            rendered = self.chezmoi("cat", "--source", ROOT, config, **profile)
            data = json.loads("\n".join(line for line in rendered if not line.lstrip().startswith("//")))
            servers = data["mcp"]["servers"]
            self.assertEqual("notes" in servers, expected)
            self.assertEqual("cua-driver" in servers, system == "darwin")

    def test_shell_editor_default_and_global_finder_ignore(self):
        (self.home / ".config/git").mkdir(parents=True)
        self.chezmoi("apply", "--source", ROOT, "--exclude=externals,scripts",
                     self.home / ".zshenv", self.home / ".config/git/ignore")
        self.env.pop("EDITOR", None)
        shell = ["zsh", "-fc", 'source "$HOME/.zshenv"; print -r -- "$EDITOR"']
        self.assertEqual(self.cmd(*shell), ["nvim"])
        self.env["EDITOR"] = "custom"
        self.assertEqual(self.cmd(*shell), ["custom"])
        self.assertEqual(self.cmd("git", "-C", self.notes, "check-ignore", "--no-index",
                                  ".DS_Store", "nested/.DS_Store", ".DS_Store.txt", ".harness/example"),
                         [".DS_Store", "nested/.DS_Store", ".harness/example"])

    def test_t3cursor_only_on_personal_mac_and_poetry_only_on_mac(self):
        cursor = {".local/bin/t3cursor", "35-t3cursor.sh", "Library/Application Support/T3Cursor/manage.sh",
                  "Library/Application Support/T3Cursor/T3Cursor.swift"}
        for system, personal, ci in (("darwin", True, False), ("darwin", False, False),
                                     ("darwin", True, True), ("linux", True, False)):
            with self.subTest(system=system, personal=personal, ci=ci):
                managed = set(self.chezmoi("managed", "--include=files,symlinks,scripts", "--source", ROOT,
                                           os_name=system, personal=personal, ci=ci))
                self.assertEqual(cursor & managed, cursor if system == "darwin" and personal and not ci else set())
                self.assertEqual("Library/Application Support/pypoetry/config.toml" in managed, system == "darwin")

    def test_poetry_changes_only_the_project_environment_preference(self):
        config = self.home / "Library/Application Support/pypoetry/config.toml"
        config.parent.mkdir(parents=True)
        def render():
            return "\n".join(self.chezmoi("cat", "--source", ROOT, config))

        self.assertEqual(tomllib.loads(render()), {"virtualenvs": {"in-project": True}})
        config.write_text('offline = true\n[virtualenvs]\ncreate = false\nin-project = false\n')
        self.assertEqual(tomllib.loads(render()), {"offline": True, "virtualenvs": {"create": False, "in-project": True}})
        current = "# keep local comments\n[virtualenvs]\nin-project = true"
        config.write_text(current)
        self.assertEqual(render(), current)

    def test_t3cursor_bootstrap_only_once_and_never_replaces_an_existing_setup(self):
        hook = "run_once_after_35-t3cursor.sh"
        shutil.copy(ROOT / hook, self.source)
        tool = self.home / ".local/bin/t3cursor"
        tool.parent.mkdir(parents=True)
        tool.write_text('#!/bin/sh\necho "$1" >> "$HOME/activation"\n')
        tool.chmod(0o755)
        self.install()
        self.chezmoi("apply")
        marker = self.home / "activation"
        self.assertEqual(marker.read_text(), "install\n")
        marker.unlink()
        self.env["CHEZMOI_COMMAND"] = "apply"
        for name in ("Applications/T3Cursor.app", "Library/LaunchAgents/local.willhard.t3cursor.plist"):
            target = self.home / name
            target.parent.mkdir(parents=True)
            target.symlink_to(self.home / "other-install")
            self.cmd("sh", ROOT / hook)
            self.assertFalse(marker.exists())
            target.unlink()

    def test_external_repositories_never_contain_each_other(self):
        for system in ("darwin", "linux"):
            paths = self.chezmoi("managed", "--include=externals", "--source", ROOT, os_name=system)
            repos = {Path(p) for p in paths}
            for repo in repos:
                self.assertTrue(repos.isdisjoint(repo.parents), f"nested git-repo: {repo}")
            for item in (".oh-my-zsh", ".config/oh-my-zsh/plugins/fzf-tab",
                         ".config/oh-my-zsh/themes/powerlevel10k"):
                self.assertEqual(Path(item) in repos, system == "darwin")
            self.assertFalse(any(repo.name == "zsh-autosuggestions" for repo in repos))

    def test_install_once_update_only_settings(self):
        self.install()
        self.assertEqual((self.vault / "home.md").read_text(), "initial")
        (self.vault / "home.md").write_text("local edits")
        (self.notes / "incoming.md").touch()
        self.commit(self.notes)
        (self.source / "dot_new-setting").write_text("updated")
        self.commit(self.source)
        self.chezmoi("update", "-R")
        self.assertEqual((self.home / ".new-setting").read_text(), "updated")
        self.assertEqual((self.vault / "home.md").read_text(), "local edits")
        self.assertFalse((self.vault / "incoming.md").exists())
        self.vault.rename(self.home / "moved")
        self.chezmoi("apply")
        self.chezmoi("update", "-R")
        self.assertFalse(self.vault.exists())

    def test_existing_vault_is_left_intact(self):
        self.vault.mkdir(parents=True)
        (self.vault / "local.md").write_text("local only")
        self.install()
        self.assertEqual(list(self.vault.iterdir()), [self.vault / "local.md"])

    def test_upgrading_an_old_install_does_not_create_a_vault(self):
        (self.source / BOOTSTRAP).unlink()
        self.install()
        shutil.copy(ROOT / BOOTSTRAP, self.source)
        self.commit(self.source)
        self.chezmoi("update", "-R")
        self.chezmoi("apply")
        self.assertFalse(self.vault.exists())

    def test_skillshare_checks_before_sync_and_propagates_conflicts(self):
        shutil.copy(ROOT / "run_after_30-skillshare-sync.sh.tmpl", self.source)
        harness = self.home / ".config/skillshare"
        sync = harness / "skills/writing-for-agents/scripts/sync-harness.sh"
        sync.parent.mkdir(parents=True)
        sync.write_text("""#!/bin/sh
case "$1" in
    --check) test -f "$HOME/delivered" ;;
    all)
        if test -f "$HOME/conflict"; then echo "skipped: local conflict" >&2; exit 3; fi
        echo delivery >> "$HOME/delivered" ;;
    *) exit 2 ;;
esac
""")
        sync.chmod(0o755)
        tools = self.home / "bin"
        tools.mkdir()
        (tools / "skillshare").symlink_to("/usr/bin/false")
        self.env["PATH"] = f"{tools}:{self.env['PATH']}"
        config = harness / "config.yaml"
        example = harness / "config.example.yaml"
        example.write_text("source: ~/.config/skillshare/skills\n")
        self.install()
        self.assertEqual(config.read_bytes(), example.read_bytes())
        config.write_text("local: true\n")
        self.chezmoi("apply")
        self.assertEqual(config.read_text(), "local: true\n")
        self.assertEqual((self.home / "delivered").read_text(), "delivery\n")
        (self.home / "delivered").unlink()
        (self.home / "conflict").touch()
        result = subprocess.run(["chezmoi", "apply", "--no-tty"], cwd=self.home, env=self.env,
                                text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("skipped: local conflict", result.stderr)
        self.assertEqual(config.read_text(), "local: true\n")
