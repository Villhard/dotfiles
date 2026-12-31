"""Exercise the actual bootstrap with isolated profiles and no network or sudo."""
import os
import shlex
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
        for name in ("sudo", "apt-get", "mise", "skillshare", "gh",
                     "tailscale", "t3", "agy", "codex", "opencode"):
            (self.bin / name).symlink_to("/usr/bin/true")
        # Ask real chezmoi where it would work. Never let the test fetch or apply.
        self.stub("chezmoi", f"""case "$1" in
    source-path|execute-template) exec {shlex.quote(shutil.which("chezmoi"))} "$@" ;;
    init|update) echo "$1" > "$HOME/chezmoi-action" ;;
    *) exit 2 ;;
esac
""")
        (self.bin / "uname").write_text("#!/bin/sh\necho Linux\n")
        (self.bin / "uname").chmod(0o755)
        self.project = self.home / "project"
        self.project.mkdir()

    def stub(self, name, body):
        executable = self.bin / name
        executable.unlink(missing_ok=True)
        executable.write_text("#!/bin/sh\n" + body)
        executable.chmod(0o755)

    def bootstrap(self, success=True, **extra_env):
        result = subprocess.run(
            ["bash", SCRIPT], cwd=self.project, capture_output=True, text=True, timeout=15,
            env={"HOME": str(self.home), "PATH": str(self.bin), "GIT_CONFIG_NOSYSTEM": "1", **extra_env},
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

    def test_existing_unmanaged_mise_file_is_not_overwritten(self):
        manifest = self.home / ".config/mise/conf.d/vps.toml"
        manifest.parent.mkdir(parents=True)
        original = "[tools]\njava = '21'\n"
        manifest.write_text(original)
        result = self.bootstrap(False)
        self.assertIn("vps.toml", result.stderr)
        self.assertEqual(manifest.read_text(), original)
        self.assertFalse((self.home / ".bashrc").exists())

    def test_first_bootstrap_manifest_upgrades_once(self):
        manifest = self.home / ".config/mise/conf.d/vps.toml"
        manifest.parent.mkdir(parents=True)
        old_tools = "starship tree-sitter ripgrep fd gh chezmoi uv bun node python go gitleaks"
        manifest.write_text('[tools]\nneovim = "0.12"\n' +
                            "".join(f'{name} = "latest"\n' for name in old_tools.split()))
        self.bootstrap()
        self.assertIn("Managed by vps-setup.sh", manifest.read_text())
        self.assertIn("lazygit", manifest.read_text())
        updated = manifest.stat().st_mtime_ns
        self.bootstrap()
        self.assertEqual(manifest.stat().st_mtime_ns, updated)

    def test_old_shell_snippets_are_removed_as_units_only(self):
        profile = self.home / ".profile"
        path = 'export PATH="$HOME/.local/bin:$HOME/.opencode/bin:$PATH"\n'
        local = "if [ -d /tmp ]; then\n" + path + "fi\n"
        old = path + 'command -v mise >/dev/null 2>&1 && eval "$(mise activate bash --shims)"\n'
        profile.write_text(local + old)
        self.bootstrap()
        self.bootstrap()
        self.assertTrue(profile.read_text().startswith(local))
        self.assertNotIn(old, profile.read_text())
        subprocess.run(["bash", "-n", profile], check=True)

    def test_rerun_keeps_local_overrides_after_the_managed_block(self):
        self.bootstrap()
        profile = self.home / ".profile"
        suffix = 'export RIPGREP_CONFIG_PATH="$HOME/custom"\nreturn'
        original = profile.read_text() + suffix
        profile.write_text(original)
        self.bootstrap()
        self.assertEqual(profile.read_text(), original)

    def test_non_bash_shell_only_uses_the_portable_paths(self):
        self.stub("mise", """case "$*" in
    'activate bash --shims') echo 'export PATH="$HOME/shims:$PATH"' ;;
    'activate bash') echo 'bash_hooks=1' ;;
esac
""")
        self.bootstrap()
        subprocess.run(
            ["/bin/sh", "-ic", 'unset BASH_VERSION; . "$HOME/.profile"; '
             'test -z "${bash_hooks:-}" && test "${PATH%%:*}" = "$HOME/shims"'],
            check=True, capture_output=True, timeout=10,
            env={"HOME": str(self.home), "PATH": str(self.bin)},
        )

    def test_existing_public_profile_never_reports_private_install_success(self):
        for location in ("other config", ".config"):
            directory = self.home / location
            config = directory / "chezmoi/chezmoi.toml"
            config.parent.mkdir(parents=True)
            config.write_text("[data]\npersonal = false\n")
            with self.subTest(location=location):
                result = self.bootstrap(False, XDG_CONFIG_HOME=str(directory))
                self.assertIn("requires personal=true", result.stderr)
                self.assertNotIn("bootstrap complete", result.stdout)
                self.assertEqual(config.read_text(), "[data]\npersonal = false\n")
                self.assertFalse((self.home / "chezmoi-action").exists())
                self.assertFalse((self.home / ".config/mise").exists())

    def test_existing_custom_source_checks_origin_and_uses_update(self):
        source = self.home / "custom/dotfiles"
        config = self.home / ".config/chezmoi/chezmoi.toml"
        config.parent.mkdir(parents=True)
        config.write_text(f'sourceDir = "{source}"\n[data]\npersonal=true\nci=false\n')
        subprocess.run(["git", "init", "-q", source], check=True)
        git = ["git", "-C", source, "config", "remote.origin.url"]
        subprocess.run([*git, "https://example.org/other.git"], check=True)
        env = {"XDG_DATA_HOME": str(self.home / "other")}
        self.assertIn("Unexpected origin", self.bootstrap(False, **env).stderr)
        self.assertFalse((self.home / "chezmoi-action").exists())
        subprocess.run([*git, "https://github.com/Villhard/dotfiles.git"], check=True)
        self.bootstrap(**env)
        self.assertEqual((self.home / "chezmoi-action").read_text().strip(), "update")

    def test_separate_client_config_directory_is_not_silently_ignored(self):
        elsewhere = self.home / "elsewhere"
        result = self.bootstrap(False, XDG_CONFIG_HOME=str(elsewhere))
        self.assertIn("XDG_CONFIG_HOME differs", result.stderr)
        self.assertNotIn("Base apt packages", result.stdout)
        self.assertFalse((self.home / ".config/mise").exists())
        (self.home / ".config").mkdir(exist_ok=True)
        elsewhere.symlink_to(self.home / ".config", target_is_directory=True)
        self.bootstrap(XDG_CONFIG_HOME=str(elsewhere))

    def test_ci_does_not_claim_to_install_a_private_profile(self):
        result = self.bootstrap(False, CI="true")
        self.assertIn("CI disables private repositories", result.stderr)
        self.assertFalse((self.home / ".config").exists())

    def test_agent_install_only_keeps_the_binary(self):
        source = self.home / ".local/share/chezmoi"
        (source / "scripts").mkdir(parents=True)
        shutil.copy(SCRIPT.parent / "scripts/install-agy.sh", source / "scripts")
        for name in ("mktemp", "ln", "rm", "chmod"):
            (self.bin / name).symlink_to(shutil.which(name))
        (self.bin / "agy").unlink()
        self.stub("curl", """cat > install.sh <<'SH'
set -eu
echo changed > "$HOME/.bashrc"
echo changed > "$ZDOTDIR/.zshrc"
mkdir -p "$XDG_CONFIG_HOME" "$HOME/.local/bin"
echo changed > "$XDG_CONFIG_HOME/installer"
printf '#!/bin/sh\\nexit 0\\n' > "$HOME/.local/bin/agy"
chmod +x "$HOME/.local/bin/agy"
SH
""")
        alias = "alias agy='echo local'\n"
        for file in (".bashrc", ".zshrc"):
            (self.home / file).write_text(alias)
        self.bootstrap(ZDOTDIR=str(self.home))
        self.assertIn(alias, (self.home / ".bashrc").read_text())
        self.assertEqual((self.home / ".zshrc").read_text(), alias)
        self.assertFalse((self.home / ".config/installer").exists())
        directory = self.home / ".local/bin"
        self.assertEqual([item.name for item in directory.iterdir()], ["agy"])
        self.assertTrue(os.access(directory / "agy", os.X_OK))
        self.stub("curl", "exit 1\n")
        self.bootstrap()

    def test_agent_install_refuses_to_replace_a_broken_link(self):
        (self.bin / "agy").unlink()
        agy = self.home / ".local/bin/agy"
        agy.parent.mkdir(parents=True)
        agy.symlink_to(self.home / "missing")
        result = subprocess.run(
            ["bash", SCRIPT.parent / "scripts/install-agy.sh"], capture_output=True, text=True,
            env={"HOME": str(self.home), "PATH": str(self.bin)}, timeout=5,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Refusing to overwrite", result.stderr)
        self.assertTrue(agy.is_symlink())
        self.assertFalse(agy.exists())

    def test_missing_binary_after_successful_installer_stops_bootstrap(self):
        (self.bin / "opencode").unlink()
        self.stub("curl", "echo 'exit 0'\n")
        result = self.bootstrap(False)
        self.assertIn("Missing opencode in PATH", result.stderr)
        self.assertNotIn("bootstrap complete", result.stdout)

    def test_file_in_path_without_execute_permission_is_not_an_installed_cli(self):
        for name in ("agy", "t3"):
            (self.bin / name).unlink()
            cli = self.home / ".local/bin" / name
            cli.parent.mkdir(parents=True, exist_ok=True)
            cli.write_text("partial download")
            cli.chmod(0o600)
            with self.subTest(name=name):
                if name == "agy":
                    result = subprocess.run(
                        ["bash", SCRIPT.parent / "scripts/install-agy.sh"], capture_output=True,
                        env={"HOME": str(self.home), "PATH": f"{cli.parent}:{self.bin}"}, timeout=5,
                    )
                    self.assertNotEqual(result.returncode, 0)
                else:
                    self.assertIn("Missing t3 in PATH", self.bootstrap(False).stderr)
                self.assertEqual(cli.read_text(), "partial download")
            cli.unlink()
            (self.bin / name).symlink_to("/usr/bin/true")

    def test_existing_opencode_v1_is_detected_before_changing_the_machine(self):
        legacy = self.home / ".opencode/bin/opencode"
        legacy.parent.mkdir(parents=True)
        legacy.write_text("#!/bin/sh\necho '1.14.2'\n")
        legacy.chmod(0o755)
        result = self.bootstrap(False)
        self.assertIn("OpenCode V1", result.stderr)
        self.assertNotIn("Base apt packages", result.stdout)
        self.assertFalse((self.home / ".config/mise").exists())

    def test_unavailable_codex_sandbox_does_not_report_success(self):
        self.stub("codex", 'test "$*" != "sandbox -- /usr/bin/true"\n')
        result = self.bootstrap(False)
        self.assertIn("Codex cannot run a sandboxed command", result.stderr)
        self.assertNotIn("bootstrap complete", result.stdout)

    def test_mise_can_change_which_opencode_will_receive_the_config(self):
        shims = self.home / "shims"
        shims.mkdir()
        old = shims / "opencode"
        old.write_text("#!/bin/sh\necho 'opencode v1.14.2'\n")
        old.chmod(0o755)
        self.stub("opencode", "echo 'opencode v2.7.0'\n")
        self.stub("mise", """case "$*" in
    'activate bash --shims') echo 'export PATH="$HOME/shims:$PATH"' ;;
esac
""")
        self.assertIn("OpenCode V1", self.bootstrap(False).stderr)
        self.assertFalse((self.home / "chezmoi-action").exists())

    def test_shell_activation_once_with_or_without_sourcing_bashrc(self):
        self.stub("mise", """case "$*" in
    'activate bash --shims') echo 'export PATH="$HOME/shims:$PATH"' ;;
    'activate bash') echo 'interactive_hooks=$((interactive_hooks+1))' ;;
esac
""")
        (self.home / "shims").mkdir()
        (self.home / "shims/test-cli").symlink_to("/usr/bin/true")
        profile = self.home / ".bash_profile"
        for setup in ("# standalone\n", '. "$HOME/.bashrc"\n', '. "$HOME/.bashrc"\nPATH="$HOME/bin"\n'):
            profile.write_text(setup)
            self.bootstrap()
            for mode in ("-ic", "-c"):
                with self.subTest(profile=setup, mode=mode):
                    code = '. "$HOME/.bash_profile"; test-cli && echo "${interactive_hooks:-0}"'
                    result = subprocess.run(
                        ["bash", "--noprofile", "--norc", mode, code], capture_output=True, text=True,
                        env={"HOME": str(self.home), "PATH": str(self.bin)}, timeout=10,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.strip(), "1" if mode == "-ic" else "0")

    def test_damaged_markers_never_drop_user_lines(self):
        begin, end = "# >>> dotfiles-vps >>>\n", "# <<< dotfiles-vps <<<\n"
        profile = self.home / ".profile"
        for markers in (begin, end, end + begin, begin + begin + end):
            with self.subTest(markers=markers):
                original = markers + "export KEEP=1\n"
                profile.write_text(original)
                self.assertIn("Invalid dotfiles-vps markers", self.bootstrap(False).stderr)
                self.assertEqual(profile.read_text(), original)
                self.assertFalse((self.home / ".bashrc").exists())

    def test_linked_profile_is_not_replaced(self):
        target = self.home / "elsewhere"
        target.write_text("# local\n")
        (self.home / ".bashrc").symlink_to(target)
        self.assertIn("non-regular profile", self.bootstrap(False).stderr)
        self.assertTrue((self.home / ".bashrc").is_symlink())
        self.assertEqual(target.read_text(), "# local\n")
