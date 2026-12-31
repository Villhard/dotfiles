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
        base = Path(temp.name).resolve()
        self.home = base / "home"
        self.home.mkdir()
        self.vault = self.home / "Documents/notes"
        self.source = base / "dotfiles"
        self.notes = base / "notes"
        self.env = dict(PATH=os.environ["PATH"], HOME=str(self.home), GIT_CONFIG_GLOBAL=str(base / "gitconfig"),
                        GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0")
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

    def cmd(self, *args):
        result = subprocess.run(args, cwd=self.home, env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, f"{args}: {result.stderr} {result.stdout}")
        return result.stdout.splitlines()

    def commit(self, repo):
        self.cmd("git", "-C", repo, "add", "-f", "-A")
        self.cmd("git", "-C", repo, "commit", "-qm", "test")

    def chezmoi(self, command, *args, personal=True):
        return self.cmd("chezmoi", command, "--no-tty", "--override-data", json.dumps({"personal": personal}), *args)

    def install(self, personal=True):
        # Refuse both reading and writing the vault when chezmoi invokes Mono.
        mono = self.home / ".config/mono-theme/mono.py"
        mono.parent.mkdir(parents=True)
        mono.write_text("import sys\nassert '--skip-vault' in sys.argv\n"
                        "sys.exit(1 if '--check' in sys.argv else 0)\n")
        self.commit(self.source)
        self.cmd("chezmoi", "init", "--no-tty", "--apply", "--promptBool",
                 f"Clone personal private repos (agent-harness, notes)={str(personal).lower()}", "Villhard/dotfiles")

    def test_public_install_skips_private_hooks_on_reapply(self):
        shutil.copy(ROOT / "run_after_30-skillshare-sync.sh.tmpl", self.source)
        self.install(personal=False)
        self.cmd("chezmoi", "apply", "--no-tty")
        self.assertFalse(self.vault.exists())
        self.assertFalse((self.home / ".config/skillshare").exists())

    def check_full_profile(self, personal):
        # Render the whole source into a disposable HOME. No packages, launchd or
        # defaults here. Every external must resolve to a local test repository.
        shutil.copytree(ROOT, self.source, dirs_exist_ok=True, symlinks=True,
                        ignore=shutil.ignore_patterns(".git", ".harness", ".DS_Store", "__pycache__"))
        prefix = "git@github.com:" if personal else "https://github.com/"
        repos = {
            ".config/nvim": prefix + "Villhard/nvim.git",
            ".config/mono-theme": prefix + "Villhard/mono-theme.git",
            ".oh-my-zsh": "https://github.com/ohmyzsh/ohmyzsh.git",
            ".config/oh-my-zsh/plugins/fzf-tab": "https://github.com/Aloxaf/fzf-tab.git",
            ".config/oh-my-zsh/themes/powerlevel10k": "https://github.com/romkatv/powerlevel10k.git",
        }
        if personal:
            repos[".config/skillshare"] = prefix + "Villhard/agent-harness.git"
        for url in repos.values():
            self.cmd("git", "config", "--global", "--add", f"url.{self.notes.as_uri()}.insteadOf", url)

        opts = ["--source", self.source, "--no-tty", "--use-builtin-git=false", "--exclude=scripts"]
        self.cmd("chezmoi", "init", "--apply", *opts, "--promptBool",
                 f"Clone personal private repos (agent-harness, notes)={str(personal).lower()}")
        for folder in repos:
            self.assertTrue((self.home / folder / ".git").is_dir(), folder)
        self.assertEqual((self.home / ".config/skillshare").exists(), personal)
        self.assertFalse(self.vault.exists())
        gitconfig = self.home / ".gitconfig"
        self.assertTrue(gitconfig.is_file(), "Missing managed .gitconfig")
        keys = self.cmd("git", "config", "--file", gitconfig, "--list", "--name-only")
        for key in ("user.name", "user.email", "init.defaultbranch", "core.editor"):
            self.assertIn(key, keys)
        self.assertEqual((self.home / ".t3").stat().st_mode & 0o777, 0o700)
        settings = json.loads((self.home / ".t3/userdata/settings.json").read_text())
        self.assertIsNone(settings["fallbackModelSelection"])
        mcp = json.loads((self.home / ".gemini/config/mcp_config.json").read_text())
        self.assertEqual(mcp["mcpServers"]["cua-driver"]["command"], str(self.home / ".local/bin/cua-driver"))
        cursor = self.home / ".local/bin/t3cursor"
        self.assertEqual(cursor.is_symlink(), personal)
        for name in ("colab-llm", "colab-safety-stop"):
            tool = self.home / ".local/bin" / name
            self.assertEqual(tool.exists(), personal, name)
            if personal:
                self.assertTrue(os.access(tool, os.X_OK), name)
        self.assertFalse((self.home / "Library/LaunchAgents").exists())
        if personal:
            self.assertTrue(os.access(cursor, os.X_OK))
        for script in self.source.glob("run_*.sh.tmpl"):
            lines = self.cmd("chezmoi", "execute-template", "--source", self.source, "--file", script)
            subprocess.run(["/bin/bash", "-n"], input="\n".join(lines), text=True, env=self.env, check=True)
        self.cmd("chezmoi", "apply", *opts)
        self.assertEqual(self.cmd("chezmoi", "status", "--source", self.source, "--exclude=externals,scripts"), [])

    def test_full_personal_profile_is_repeatable(self):
        self.check_full_profile(True)
        # A profile change should stop managing personal files without deleting
        # existing local data. OpenCode integrations follow the active profile.
        config = self.home / ".config/chezmoi/chezmoi.toml"
        previous = config.read_text()
        harness = self.home / ".config/skillshare/home.md"
        harness.write_text("local edits")
        catalog = self.home / ".config/colab-llm/catalog.json"
        catalog.parent.mkdir()
        catalog.write_text('{"models": {}}')
        for personal in (False, True):
            with self.subTest(personal=personal):
                config.write_text(previous if personal else previous.replace("personal = true", "personal = false"))
                self.cmd("chezmoi", "apply", "--no-tty", "--source", self.source, "--exclude=externals,scripts")
                lines = (self.home / ".config/opencode/opencode.jsonc").read_text().splitlines()
                data = json.loads("\n".join(line for line in lines if not line.lstrip().startswith("//")))
                self.assertEqual("notes" in data["mcp"]["servers"], personal)
                self.assertEqual("colab" in data["providers"], personal)
                self.assertTrue((self.home / ".local/bin/colab-llm").is_file())
                self.assertEqual(catalog.read_text(), '{"models": {}}')
                self.assertEqual(harness.read_text(), "local edits")
                self.assertFalse((self.home / "Library/LaunchAgents").exists())

    def test_full_public_profile_is_repeatable(self):
        self.check_full_profile(False)

    def test_one_file_round_trip_leaves_other_settings_and_scripts_alone(self):
        relative = "dot_config/ghostty/config"
        source = self.source / relative
        source.parent.mkdir(parents=True)
        source.write_text("font-size = 16\n")
        (self.source / "dot_unrelated").write_text("unchanged")
        (self.source / "run_after_99-probe.sh").write_text(
            '#!/bin/sh\ntouch "$HOME/unexpected-run"\nexit 1\n'
        )
        self.commit(self.source)
        self.cmd("chezmoi", "init", "--no-tty", "--promptBool",
                 "Clone personal private repos (agent-harness, notes)=false", "Villhard/dotfiles")
        target = self.home / ".config/ghostty/config"
        self.cmd("chezmoi", "apply", "--no-tty", "--parent-dirs", target)
        repo = Path(self.cmd("chezmoi", "source-path")[0])
        first = self.cmd("git", "-C", repo, "rev-parse", "HEAD")[0]
        target.write_text("font-size = 17\n")
        self.cmd("chezmoi", "re-add", target)
        self.assertEqual((repo / relative).read_text(), target.read_text())
        self.commit(repo)
        self.cmd("git", "-C", repo, "restore", "--source", first, "--worktree", "--", relative)
        self.cmd("chezmoi", "apply", "--no-tty", target)
        self.cmd("chezmoi", "verify", target)
        self.assertEqual(target.read_text(), "font-size = 16\n")
        self.assertFalse((self.home / ".unrelated").exists())
        self.assertFalse((self.home / "unexpected-run").exists())

    def test_rejects_non_mac_before_prompting_or_writing_config(self):
        # init renders the config before --override-data takes effect.
        template = self.source / ".chezmoi.toml.tmpl"
        template.write_text('{{- $_ := set .chezmoi "os" "linux" -}}\n' + template.read_text())
        config = self.home / ".config/chezmoi/chezmoi.toml"
        for args in ([], ["--apply"]):
            with self.subTest(args=args):
                result = subprocess.run(
                    ["chezmoi", "init", "--no-tty", "--source", self.source, *args],
                    cwd=self.home, env=self.env, text=True, capture_output=True,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("These dotfiles require macOS.", result.stderr)
                self.assertFalse(config.exists())

    def test_rejects_non_mac_before_applying_files(self):
        (self.source / "dot_example").write_text("would be installed")
        result = subprocess.run(
            ["chezmoi", "apply", "--no-tty", "--source", self.source, "--override-data",
             json.dumps({"chezmoi": {"os": "linux"}, "personal": True})],
            cwd=self.home, env=self.env, text=True, capture_output=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("These dotfiles require macOS.", result.stderr)
        self.assertFalse((self.home / ".example").exists())
        self.assertFalse(self.vault.exists())

    def test_personal_scripts_and_repositories(self):
        for personal in (True, False):
            with self.subTest(personal=personal):
                scripts = self.chezmoi("managed", "--include=scripts", "--source", ROOT, personal=personal)
                for name in ("15-notes.sh", "30-skillshare-sync.sh", "35-t3cursor.sh"):
                    self.assertEqual(name in scripts, personal, name)
                for name in ("10-brew-bundle.sh", "40-macos-defaults.sh", "45-gitleaks-hooks.sh"):
                    self.assertIn(name, scripts)
                externals = self.chezmoi("managed", "--include=externals", "--source", ROOT, personal=personal)
                self.assertNotIn("Documents/notes", externals)
                self.assertEqual(".config/skillshare" in externals, personal)
                self.assertIn(".config/mono-theme", externals)

    def test_personal_tools_and_opencode_integrations(self):
        for personal in (True, False):
            with self.subTest(personal=personal):
                files = self.chezmoi("managed", "--include=files", "--source", ROOT, personal=personal)
                for name in ("search_notes", "colab-llm", "colab-safety-stop"):
                    self.assertEqual(f".local/bin/{name}" in files, personal, name)
                self.assertFalse(any(f.startswith("Library/LaunchAgents/") for f in files))
                config = self.home / ".config/opencode/opencode.jsonc"
                rendered = self.chezmoi("cat", "--source", ROOT, config, personal=personal)
                data = json.loads("\n".join(line for line in rendered if not line.lstrip().startswith("//")))
                servers = data["mcp"]["servers"]
                self.assertEqual("notes" in servers, personal)
                self.assertIn("cua-driver", servers)
                self.assertIn("dictator", servers)
                self.assertEqual("colab" in data["providers"], personal)

    def test_zshenv_without_optional_secrets_succeeds_in_strict_shells(self):
        shutil.copy(ROOT / "dot_zshenv", self.home / ".zshenv")
        command = ["/bin/zsh", "-fec", 'source "$HOME/.zshenv"; print -r -- "${QA_VALUE-empty}"']
        self.assertEqual(self.cmd(*command), ["empty"])
        optional = self.home / ".config/secrets/env"
        optional.parent.mkdir(parents=True)
        optional.write_text("export QA_VALUE=fixture\n")
        self.assertEqual(self.cmd(*command), ["fixture"])
        optional.write_text("return 7\n")
        result = subprocess.run(command, cwd=self.home, env=self.env, capture_output=True)
        self.assertEqual(result.returncode, 7)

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

    def prepare_browser_setup(self):
        # Keep redirects outside the managed ~/.gitconfig. Only file:// is allowed.
        for item in (".chezmoiexternal.toml.tmpl", "dot_gitconfig.tmpl", "dot_config/gh/private_config.yml"):
            (self.source / item).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / item, self.source / item)
        self.commit(self.source)
        rewrite = f"url.{self.notes.as_uri()}.insteadOf"
        self.cmd("git", "config", "--global", "--unset-all", rewrite)
        for repo in ("Villhard/nvim", "Villhard/mono-theme", "ohmyzsh/ohmyzsh",
                     "romkatv/powerlevel10k", "Aloxaf/fzf-tab"):
            self.cmd("git", "config", "--global", "--add", rewrite, f"https://github.com/{repo}.git")
        self.env["GIT_CONFIG_SYSTEM"] = self.env.pop("GIT_CONFIG_GLOBAL")
        self.env.pop("GIT_CONFIG_NOSYSTEM")
        self.env["REWRITE"] = rewrite

        # The private remotes become reachable only after the simulated login.
        tools = self.home / "bin"
        tools.mkdir()
        self.env["TEST_CHEZMOI"] = shutil.which("chezmoi")
        self.env["PATH"] = f"{tools}:{self.env['PATH']}"
        for name, body in {
            # Use real chezmoi, but read any confirmation from this test's input.
            "chezmoi": 'exec "$TEST_CHEZMOI" --no-tty "$@"',
            "brew": 'test "$1" = shellenv',
            "curl": "exit 91",
            "mise": 'test "$PWD" = "$HOME" && test "$1" = install',
            "gh": """case "$*" in
    "auth status"*) test -f "$HOME/logins" ;;
    "auth login "*--web*)
        test -f "$HOME/.config/gh/config.yml"
        git config --get-urlmatch credential.helper https://github.com | grep -q 'gh auth git-credential'
        for repo in agent-harness notes; do
            git config --file "$GIT_CONFIG_SYSTEM" --add "$REWRITE" "https://github.com/Villhard/$repo.git"
        done
        echo login >> "$HOME/logins" ;;
    *) exit 92 ;;
esac""",
        }.items():
            tool = tools / name
            tool.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
            tool.chmod(0o755)

    def run_mac_setup(self, answers, *, success=True):
        result = subprocess.run(["/bin/bash", ROOT / "scripts/setup-mac.sh"], input=answers,
                                cwd=self.home, env=self.env, text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode == 0, success, result.stderr + result.stdout)
        return result

    def test_setup_mac_browser_login_persists_through_apply_and_update(self):
        self.prepare_browser_setup()
        for choice in ("1\n", ""):
            self.run_mac_setup(choice)
            self.assertEqual((self.home / "logins").read_text(), "login\n")
            self.assertEqual((self.vault / "home.md").read_text(), "initial")
        self.cmd("chezmoi", "update", "-R", "--no-tty")
        for folder, slug in ((self.vault, "notes"), (self.home / ".config/skillshare", "agent-harness")):
            self.assertEqual(self.cmd("git", "-C", folder, "config", "--get", "remote.origin.url"),
                             [f"https://github.com/Villhard/{slug}.git"])
        self.assertEqual(self.cmd("git", "config", "--get-urlmatch", "credential.helper", "https://github.com"),
                         ["!gh auth git-credential"])

    def test_setup_mac_reuses_public_profile_after_browser_login(self):
        self.prepare_browser_setup()
        self.run_mac_setup("1\n")
        config = self.home / ".config/chezmoi/chezmoi.toml"
        public = config.read_text().replace("personal = true", "personal = false")
        self.assertIn("githubHTTPS = true", public)
        config.write_text(public)
        (self.home / "bin/gh").write_text("#!/bin/sh\nexit 92\n")
        private_files = (self.vault / "home.md", self.home / ".config/skillshare/home.md")
        for path in private_files:
            path.write_text("local edits")

        self.cmd("chezmoi", "apply", "--no-tty")
        self.run_mac_setup("")
        self.assertEqual(config.read_text(), public)
        self.assertNotIn("gh auth git-credential", (self.home / ".gitconfig").read_text())
        for path in private_files:
            self.assertEqual(path.read_text(), "local edits")

    def test_setup_mac_asks_before_replacing_existing_git_and_gh_files(self):
        self.prepare_browser_setup()
        configs = {
            self.home / ".gitconfig": "[user]\n    name = Local name\n",
            self.home / ".config/gh/config.yml": "editor: vim\n",
        }
        for item, content in configs.items():
            item.parent.mkdir(parents=True, exist_ok=True)
            item.write_text(content)
        for choice, target in (("1\nn\n", ".gitconfig"), ("y\n\n", ".config/gh/config.yml")):
            result = self.run_mac_setup(choice, success=False)
            self.assertIn(f"~/{target}", result.stderr)
            self.assertFalse((self.home / "logins").exists())
            for item, content in configs.items():
                self.assertEqual(item.read_text(), content)
        self.run_mac_setup("y\ny\n")
        self.assertEqual((self.vault / "home.md").read_text(), "initial")

    def test_t3cursor_only_on_personal_mac_and_poetry_only_on_mac(self):
        cursor = {".local/bin/t3cursor", "35-t3cursor.sh", "Library/Application Support/T3Cursor/manage.sh",
                  "Library/Application Support/T3Cursor/T3Cursor.swift"}
        for personal in (True, False):
            with self.subTest(personal=personal):
                managed = set(self.chezmoi("managed", "--include=files,symlinks,scripts", "--source", ROOT,
                                           personal=personal))
                self.assertEqual(cursor & managed, cursor if personal else set())
                self.assertIn("Library/Application Support/pypoetry/config.toml", managed)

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
        for personal in (True, False):
            paths = self.chezmoi("managed", "--include=externals", "--source", ROOT, personal=personal)
            repos = {Path(p) for p in paths}
            for repo in repos:
                self.assertTrue(repos.isdisjoint(repo.parents), f"nested git-repo: {repo}")
            for item in (".oh-my-zsh", ".config/oh-my-zsh/plugins/fzf-tab",
                         ".config/oh-my-zsh/themes/powerlevel10k"):
                self.assertIn(Path(item), repos)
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
