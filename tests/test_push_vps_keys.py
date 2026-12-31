import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/push-vps-keys.py"


def make_fake_ssh(bin_dir: Path, remote_home: Path, t3_exit: int = 0) -> tuple[Path, Path, Path]:
    ssh_log = bin_dir / "ssh.called"
    t3_log = bin_dir / "t3.called"
    fake_t3 = remote_home / ".local/bin/t3"
    fake_t3.parent.mkdir(parents=True, exist_ok=True)
    fake_t3.write_text(
        f"#!/usr/bin/env bash\nprintf '%s\\n' \"$*\" >> '{t3_log}'\nexit {t3_exit}\n",
        encoding="utf-8",
    )
    fake_t3.chmod(0o755)

    fake_ssh = bin_dir / "fake-ssh"
    fake_ssh.write_text(
        "#!/usr/bin/env python3\n"
        "import os, subprocess, sys\n"
        f"open('{ssh_log}', 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
        "env = dict(os.environ)\n"
        f"env['HOME'] = '{remote_home}'\n"
        f"env['T3_BIN'] = '{fake_t3}'\n"
        # OpenSSH joins the arguments. The login shell parses the resulting string.
        "res = subprocess.run(['/bin/sh', '-c', ' '.join(sys.argv[2:])], env=env)\n"
        "raise SystemExit(res.returncode)\n",
        encoding="utf-8",
    )
    fake_ssh.chmod(0o755)
    return fake_ssh, ssh_log, t3_log


class PushVpsKeysTest(unittest.TestCase):
    def run_push(self, secrets_dir: Path, fake_ssh: Path, target: str = "dev@vps"):
        env = dict(os.environ)
        env["PUSH_VPS_KEYS_SSH"] = str(fake_ssh)
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--secrets-dir", str(secrets_dir), target],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_empty_secrets_dir_aborts_before_ssh(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            secrets = root / "secrets"
            secrets.mkdir()
            fake_ssh, ssh_log, _ = make_fake_ssh(root, root / "remote")
            res = self.run_push(secrets, fake_ssh)
            self.assertNotEqual(res.returncode, 0)
            self.assertFalse(ssh_log.exists())

    def test_rejects_newline_and_nul_without_leaking_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            secrets = root / "secrets"
            secrets.mkdir()
            secrets.joinpath("openrouter_api_key").write_text("dummy-secret-1\nline2\n", encoding="utf-8")
            fake_ssh, ssh_log, _ = make_fake_ssh(root, root / "remote")
            res = self.run_push(secrets, fake_ssh)
            self.assertNotEqual(res.returncode, 0)
            self.assertFalse(ssh_log.exists())
            self.assertNotIn("dummy-secret-1", res.stderr)

    def test_merges_partial_keys_preserves_other_vars_fixes_mode_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            secrets = root / "secrets"
            secrets.mkdir()
            secrets.joinpath("openrouter_api_key").write_text("or-val-123\n", encoding="utf-8")
            secrets.joinpath("subqai_api_key").write_text("subq val #1\n", encoding="utf-8")

            remote = root / "remote"
            t3_dir = remote / ".t3"
            t3_dir.mkdir(parents=True)
            service_env = t3_dir / "service.env"
            service_env.write_text(
                "# keep comment\n"
                "T3CODE_LAN=true\n"
                "export OPENROUTER_API_KEY='old-1'\n"
                "OPENROUTER_API_KEY=old-dup\n"
                "REFUSELESS_API_KEY=keep-unpushed\n",
                encoding="utf-8",
            )
            service_env.chmod(0o644)

            fake_ssh, ssh_log, t3_log = make_fake_ssh(root, remote)
            res = self.run_push(secrets, fake_ssh)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertNotIn("or-val-123", ssh_log.read_text() + res.stdout + res.stderr)
            self.assertEqual(stat.S_IMODE(service_env.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(t3_dir.stat().st_mode), 0o700)

            content = service_env.read_text(encoding="utf-8")
            self.assertIn("# keep comment\n", content)
            self.assertIn("T3CODE_LAN=true\n", content)
            self.assertIn("REFUSELESS_API_KEY=keep-unpushed\n", content)
            self.assertNotIn("export OPENROUTER_API_KEY", content)
            self.assertNotIn("old-dup", content)
            self.assertEqual(content.count("OPENROUTER_API_KEY="), 1)
            self.assertIn("OPENROUTER_API_KEY=or-val-123\n", content)
            self.assertIn('SUBQAI_API_KEY="subq val #1"\n', content)
            self.assertEqual(t3_log.read_text(encoding="utf-8").strip(), "service restart")

            # Re-running produces identical content without duplicating lines.
            res2 = self.run_push(secrets, fake_ssh)
            self.assertEqual(res2.returncode, 0, res2.stderr)
            self.assertEqual(service_env.read_text(encoding="utf-8"), content)

    def test_refuses_linked_source_or_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            secrets = root / "secrets"
            secrets.mkdir()
            remote = root / "remote"
            fake_ssh, ssh_log, t3_log = make_fake_ssh(root, remote)
            other = root / "unmanaged"
            other.write_text("unchanged")
            source = secrets / "openrouter_api_key"
            source.symlink_to(other)
            self.assertNotEqual(self.run_push(secrets, fake_ssh).returncode, 0)
            self.assertFalse(ssh_log.exists())
            source.unlink()
            source.write_text("test-only-value")
            (remote / ".t3").mkdir()
            dest = remote / ".t3/service.env"
            dest.symlink_to(other)
            self.assertNotEqual(self.run_push(secrets, fake_ssh).returncode, 0)
            self.assertTrue(dest.is_symlink())
            self.assertFalse(t3_log.exists())
            self.assertEqual(other.read_text(), "unchanged")

    def test_restart_failure_reports_file_updated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            secrets = root / "secrets"
            secrets.mkdir()
            secrets.joinpath("openrouter_api_key").write_text("or-val-123\n", encoding="utf-8")
            remote = root / "remote"
            fake_ssh, _, _ = make_fake_ssh(root, remote, t3_exit=1)
            res = self.run_push(secrets, fake_ssh)
            self.assertEqual(res.returncode, 2)
            self.assertIn("Updated", res.stderr)
            self.assertTrue((remote / ".t3/service.env").exists())

    def test_write_failure_does_not_restart_t3(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            secrets = root / "secrets"
            secrets.mkdir()
            secrets.joinpath("openrouter_api_key").write_text("or-val-123\n", encoding="utf-8")
            remote = root / "remote"
            t3_dir = remote / ".t3"
            t3_dir.mkdir(parents=True)
            # Making service.env a directory forces os.replace to fail without touching restart.
            (t3_dir / "service.env").mkdir()
            fake_ssh, _, t3_log = make_fake_ssh(root, remote)
            res = self.run_push(secrets, fake_ssh)
            self.assertNotEqual(res.returncode, 0)
            self.assertFalse(t3_log.exists())


if __name__ == "__main__":
    unittest.main()
