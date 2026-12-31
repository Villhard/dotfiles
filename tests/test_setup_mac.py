"""Run the Terminal entrypoint with stub installers, Git and clients in a disposable HOME."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/setup-mac.sh"
ORIGIN = "https://github.com/Villhard/dotfiles.git"
APPLY = "chezmoi apply"

# Only config queries reach the real Git, in the fixture HOME with no system config.
CHECK_HELPER = r"""
check_helper() {
    test "$("$TEST_GIT" config --get-urlmatch credential.helper https://github.com/Villhard/notes.git)" = '!gh auth git-credential'
    if [ -n "${KEEP:-}" ]; then
        test "$("$TEST_GIT" config --get fixture.keep)" = "$KEEP"
    fi
}
"""


class MacSetupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "New Mac"
        self.project = self.home / "project"
        self.bin = self.home / "bin"
        self.brew = self.home / "brew/bin"
        self.commands = self.home / "commands"
        self.config = self.home / "chezmoi config"
        self.source = self.home / "custom source"
        self.log = self.home / "calls"
        for path in (self.project, self.bin, self.brew, self.commands):
            path.mkdir(parents=True)
        # A pristine PATH alone would still find the developer's Homebrew.
        self.script = SCRIPT.read_text().replace("/opt/homebrew/bin", "$HOME/brew/bin").replace(
            "/usr/local/bin", "$HOME/intel/bin")
        self.env = {"HOME": str(self.home), "PATH": str(self.bin), "GIT_ALLOW_PROTOCOL": "file",
                    "TEST_GIT": shutil.which("git"), "GIT_CONFIG_GLOBAL": str(self.home / ".gitconfig"),
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0", "CDPATH": str(self.project)}
        self.stub("uname", 'echo "${PLATFORM:-Darwin}"')
        self.stub("curl", r"""
test "$*" = "-qfsSL --proto =https --proto-redir =https https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh"
echo '/bin/ln -s "$HOME/commands/brew" "$HOME/brew/bin/brew"'
test "${DOWNLOAD_FAIL:-}" != yes
""")
        self.stub("brew", r"""
case "$*" in
    "shellenv bash") echo 'export PATH="$HOME/installed:$PATH"' ;;
    "install chezmoi"|"install gh"|"install git")
        /bin/mkdir -p "$HOME/installed"
        /bin/ln -s "$HOME/commands/$2" "$HOME/installed/$2" ;;
    *) exit 20 ;;
esac
""", available=False)
        self.stub("git", CHECK_HELPER + r"""
case "$1" in
    -C) test "$2" = "$HOME/custom source"
        shift 2
        test "$*" = "config --local --get remote.origin.url"
        echo "${ORIGIN:-https://github.com/Villhard/dotfiles.git}" ;;
    ls-remote)
        test "$2" = --exit-code
        test "$4" = HEAD
        test "$GIT_TERMINAL_PROMPT" = 0
        case "$3" in
            git@github.com:Villhard/*) test "${SSH_OK:-}" = yes ;;
            https://github.com/Villhard/*) check_helper; test -f "$HOME/signed-in" ;;
            *) exit 22 ;;
        esac
        test "${DENY:-}" != "${3##*/}" ;;
    *) exit 21 ;;
esac
""")
        self.stub("gh", CHECK_HELPER + r"""
case "$*" in
    'auth status --hostname github.com') test -f "$HOME/signed-in" ;;
    'auth login --hostname github.com --web --git-protocol https')
        test -f "$HOME/.gitconfig"
        test -f "$HOME/.config/gh/config.yml"
        check_helper
        test "${CANCEL:-}" != yes
        : > "$HOME/signed-in" ;;
    *) exit 24 ;;
esac
""", available=False)
        self.stub("chezmoi", CHECK_HELPER + r"""
src="$HOME/custom source"
cfg="$HOME/chezmoi config"
case "$1" in
    source-path) echo "$src" ;;
    execute-template)
        case "$2" in
            *configFile*) echo "$cfg" ;;
            *githubHTTPS*) /bin/cat "$cfg" ;;
            *) exit 25 ;;
        esac ;;
    init)
        test ! -e "$cfg"
        test "$2" = --promptBool
        test "$4" = https://github.com/Villhard/dotfiles.git
        /bin/mkdir -p "$src/.git"
        test "${FAIL_INIT:-}" != yes
        echo "${3##*=} $DOTFILES_GITHUB_HTTPS" > "$cfg" ;;
    status)
        test "$2" = --exclude=externals,scripts
        if [ "${CHANGED:-}" = "$3" ]; then echo " M $3"; fi ;;
    apply)
        if [ "$#" -eq 1 ]; then
            if [ "$(/bin/cat "$cfg")" = 'true true' ]; then check_helper; fi
            test "${FAIL_APPLY:-}" != yes
            /bin/ln -sf "$HOME/commands/mise" "$HOME/bin/mise"
        else
            test "$2" = --exclude=externals,scripts
            case "$3" in
                "$HOME/.gitconfig") echo '# managed' > "$3" ;;
                "$HOME/.config/gh") /bin/mkdir -p "$3"; echo managed > "$3/config.yml" ;;
                *) exit 26 ;;
            esac
        fi ;;
    *) exit 27 ;;
esac
""", available=False)
        self.stub("mise", 'test "$*" = install && test "$PWD" = "$HOME" && '
                  'test "${GIT_CONFIG_COUNT:-0}" = "${ORIGINAL_COUNT:-0}"', available=False)

    def stub(self, name, body, available=True):
        command = self.commands / name
        command.write_text('#!/bin/sh\nset -eu\nprintf "%s %s\\n" "${0##*/}" "$*" >> "$HOME/calls"\n' + body + "\n")
        command.chmod(0o755)
        if available:
            (self.bin / name).symlink_to(command)

    def run_setup(self, answer="", *, success=True, **extra):
        self.log.write_text("")
        result = subprocess.run(["/bin/bash", "-c", self.script], input=answer, cwd=self.project,
                                env={**self.env, **extra}, capture_output=True, text=True, timeout=10)
        self.calls = self.log.read_text().splitlines()
        self.assertEqual(result.returncode == 0, success, (result.stderr, result.stdout, self.calls))
        return result

    def test_public_from_scratch_without_git_or_homebrew(self):
        (self.bin / "git").unlink()
        self.run_setup("2\n")
        self.assertEqual(self.config.read_text(), "false false\n")
        self.assertIn("brew install git", self.calls)
        self.assertIn("brew install chezmoi", self.calls)
        self.assertEqual(self.calls[-2:], [APPLY, "mise install"])
        self.assertFalse(any("gh " in c or "install gh" in c or "ls-remote" in c for c in self.calls))

    def test_working_ssh_needs_no_browser_or_gh(self):
        (self.brew / "brew").symlink_to(self.commands / "brew")
        self.run_setup("1\n", SSH_OK="yes")
        self.assertEqual(self.config.read_text(), "true false\n")
        self.assertFalse(any(c.startswith(("curl ", "gh ")) or c == "brew install gh" for c in self.calls))
        for repo in ("agent-harness", "notes"):
            self.assertIn(f"git ls-remote --exit-code git@github.com:Villhard/{repo}.git HEAD", self.calls)

    def test_browser_setup_and_reuse_after_apply_failed(self):
        self.run_setup("1\n", success=False, FAIL_APPLY="yes")
        self.assertEqual(self.config.read_text(), "true true\n")
        self.assertIn("gh auth login --hostname github.com --web --git-protocol https", self.calls)
        for repo in ("agent-harness", "notes"):
            self.assertIn(f"git ls-remote --exit-code https://github.com/Villhard/{repo}.git HEAD", self.calls)
        self.assertEqual(self.calls[-1], APPLY)
        self.run_setup("2\n", SSH_OK="yes")
        self.assertFalse(any(c.startswith(("curl ", "brew install", "chezmoi init", "gh auth login"))
                             or "git@github.com" in c for c in self.calls))
        self.assertEqual(self.config.read_text(), "true true\n")
        self.assertEqual(self.calls[-2:], [APPLY, "mise install"])

    def test_cached_web_sign_in_preserves_existing_configs(self):
        (self.home / "signed-in").touch()
        paths = (self.home / ".gitconfig", self.home / ".config/gh/config.yml")
        for path in paths:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("# custom\n")
        self.run_setup("1\n")
        self.assertFalse(any(c.startswith(("gh auth login", "chezmoi apply --exclude")) for c in self.calls))
        for path in paths:
            self.assertEqual(path.read_text(), "# custom\n")

    def test_existing_gitconfig_and_inherited_git_options_are_used_during_login(self):
        config = self.home / ".gitconfig"
        original = "[credential]\n    helper = osxkeychain\n"
        config.write_text(original)
        self.run_setup("1\n", GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="fixture.keep",
                       GIT_CONFIG_VALUE_0="local value", KEEP="local value", ORIGINAL_COUNT="1")
        self.assertIn("gh auth login --hostname github.com --web --git-protocol https", self.calls)
        self.assertEqual(config.read_text(), original)
        self.assertEqual(self.calls[-2:], [APPLY, "mise install"])

    def test_access_denied_stops_before_general_apply(self):
        for repo in ("agent-harness", "notes"):
            with self.subTest(repo=repo):
                result = self.run_setup("1\n", success=False, DENY=repo + ".git")
                self.assertIn("Villhard/" + repo, result.stderr)
                self.assertNotIn(APPLY, self.calls)
                self.assertNotIn("mise install", self.calls)

    def test_cancelled_browser_login_can_retry(self):
        self.run_setup("1\n", success=False, CANCEL="yes")
        self.assertNotIn(APPLY, self.calls)
        self.run_setup()
        self.assertEqual(self.config.read_text(), "true true\n")
        self.assertEqual(self.calls[-1], "mise install")

    def test_failed_download_is_never_executed(self):
        self.run_setup("2\n", success=False, DOWNLOAD_FAIL="yes")
        self.assertFalse((self.brew / "brew").exists())
        self.assertFalse(self.config.exists())

    def test_interrupted_init_resumes_with_the_correct_source(self):
        self.run_setup("2\n", success=False, FAIL_INIT="yes")
        self.assertFalse(self.config.exists())
        self.run_setup("2\n")
        self.assertEqual(self.config.read_text(), "false false\n")
        self.run_setup("1\n")
        self.assertFalse(any(c.startswith(("chezmoi init", "git ls-remote", "gh ")) for c in self.calls))

    def test_existing_ssh_profile_does_not_silently_change_protocol(self):
        self.run_setup("1\n", SSH_OK="yes")
        result = self.run_setup("2\n", success=False, ORIGIN="git@github.com:Villhard/dotfiles.git")
        self.assertIn("SSH", result.stderr)
        self.assertEqual(self.config.read_text(), "true false\n")
        self.assertNotIn(APPLY, self.calls)
        self.assertNotIn("brew install gh", self.calls)

    def test_foreign_source_or_unrecognized_profile_stops(self):
        (self.source / ".git").mkdir(parents=True)
        self.config.write_text("unknown\n")
        for origin in ("https://example.invalid/other.git", ORIGIN):
            with self.subTest(origin=origin):
                self.run_setup("1\n", success=False, ORIGIN=origin)
                self.assertEqual(self.config.read_text(), "unknown\n")
                self.assertFalse(any(c.startswith(("chezmoi init", "chezmoi apply", "git ls-remote")) for c in self.calls))

    def test_non_mac_stops_before_downloading(self):
        self.run_setup("1\n", success=False, PLATFORM="Linux")
        self.assertEqual(self.calls, ["uname -s"])

    def test_missing_or_invalid_choice_is_not_public_consent(self):
        for answer in ("", "x\n"):
            with self.subTest(answer=answer):
                self.run_setup(answer, success=False)
                self.assertFalse(self.config.exists())
                self.assertNotIn(APPLY, self.calls)
