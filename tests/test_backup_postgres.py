import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("backup_postgres", ROOT / "scripts/backup-postgres.py")
pg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pg)


class PostgresBackupTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.base = self.home / "svc/example"
        (self.base / "monitoring").mkdir(parents=True)
        self.dest = self.home / "out"
        self.dest.mkdir()
        self.plan = self.home / "postgres.json"
        self.data = dict(project="example", service="database", volume="example_pg",
                         files=["compose.yaml", "monitoring/app.yml"])
        self.plan.write_text(json.dumps(self.data))
        self.plan.chmod(0o600)
        self.dump = self.dest / "database.dump"

    def test_only_selected_files_and_no_compose_password_default(self):
        compose = self.base / "compose.yaml"
        original = "pass: ${UI_PASSWORD:-fixture}\nurl: ${URL:-local}\ntoken: ${APP_TOKEN}\n"
        compose.write_text(original)
        (self.base / ".env").write_text("private\n")
        (self.base / "monitoring/app.yml").write_text("ok\n")
        (self.base / "monitoring/private.yml").touch()
        (self.base / "old.dump").touch()
        with patch.object(pg, "HOME", self.home), patch.object(subprocess, "run") as scan:
            data, base = pg.sources(self.plan)
            pg.stage_config(base, data["files"], self.dest)
        self.assertEqual(scan.call_args.args[0][0], "gitleaks")
        self.assertTrue(scan.call_args.kwargs["check"])
        self.assertEqual(compose.read_text(), original)
        self.assertEqual((self.dest / "compose.yaml").read_text(), original.replace(":-fixture", ":?required"))
        self.assertEqual({str(p.relative_to(self.dest)) for p in self.dest.rglob("*") if p.is_file()},
                         set(self.data["files"]))

    def test_unsafe_plans_and_linked_configs_are_rejected(self):
        for name in (".env", "monitoring/../private.yml", "monitoring/.env.json",
                     "/monitoring/a.yml", "monitoring/metrics.db", "monitoring"):
            self.plan.write_text(json.dumps(dict(self.data, files=["compose.yaml", name])))
            with self.subTest(name=name), self.assertRaises(ValueError):
                pg.sources(self.plan)
        self.plan.write_text(json.dumps(self.data))
        self.plan.chmod(0o644)
        with self.assertRaises(ValueError):
            pg.sources(self.plan)
        (self.base / "compose.yaml").symlink_to(self.plan)
        with self.assertRaises(ValueError):
            pg.stage_config(self.base, ["compose.yaml"], self.dest)

    def state(self, status="running", volume="example_pg", started="start"):
        return (f"sha256:example\n{status}\n{started}\nend\n{self.base}\n{volume}\n@@\n"
                f"POSTGRES_USER=owner\nPOSTGRES_DB=app\nPGDATA={pg.PGDATA}")

    def capture(self, *answers):
        with patch.object(pg, "SOCKET"), patch.object(pg, "docker", side_effect=answers), \
                patch.object(subprocess, "run") as run:
            pg.database(self.data, self.base, self.dump)
        self.assertEqual(run.call_count, 2)
        dump, verify = run.call_args_list
        self.assertIn("pg_restore", verify.args[0])
        self.assertIn("--file=/dev/null", verify.args[0])
        self.assertTrue(dump.kwargs["check"] and verify.kwargs["check"])
        return dump.args[0][len(pg.DOCKER):]

    def test_running_database_uses_pg_dump_without_restarting_it(self):
        args = self.capture("id", self.state(), "id", self.state())
        self.assertEqual(args[:5], ["exec", "--user", "postgres", "id", "pg_dump"])
        self.assertIn("-Fc", args)

    def test_stopped_database_uses_isolated_copy(self):
        state = self.state("exited")
        args = self.capture("id", state, "", "id", state)
        self.assertEqual(args[0], "run")
        self.assertEqual(args[args.index("--network") + 1], "none")
        self.assertIn("readonly,volume-nocopy", args[args.index("--mount") + 1])
        self.assertIn("pg_controldata", pg.COLD_DUMP)
        self.assertIn("pg_ctl -D /tmp/cluster", pg.COLD_DUMP)

    def test_failed_checks_never_start_copying_a_stopped_database(self):
        # The real container invokes /bin/sh -euc. A test or a pipeline can
        # otherwise hide a failed command substitution from errexit.
        tools = self.home / "bin"
        tools.mkdir()
        (tools / "grep").symlink_to(shutil.which("grep"))
        for name, body in {
            "pg_controldata": 'echo "Database cluster state: shut down"\n[ "$FAIL" != control ]',
            "find": '[ "$FAIL" != find ]',
            "cp": 'echo unexpected > copied; exit 42',
        }.items():
            path = tools / name
            path.write_text("#!/bin/sh\n" + body + "\n")
            path.chmod(0o755)
        for step in ("control", "find", "none"):
            with self.subTest(step=step):
                marker = self.home / "copied"
                marker.unlink(missing_ok=True)
                result = subprocess.run(
                    ["/bin/sh", "-euc", pg.COLD_DUMP, "dump", "owner", "app"],
                    env={"PGDATA": str(self.base), "PATH": str(tools), "FAIL": step}, cwd=self.home,
                    capture_output=True, timeout=5,
                )
                self.assertEqual(result.returncode, 42 if step == "none" else 1)
                self.assertEqual(marker.exists(), step == "none")

    def test_refuse_ambiguous_busy_or_changing_source(self):
        for answers in (("",), ("one\ntwo",), ("id", self.state("paused")),
                        ("id", self.state(volume="wrong")), ("id", self.state("exited"), "writer"),
                        ("id", self.state(), "id", self.state(started="again"))):
            with self.subTest(answers=answers), self.assertRaises(ValueError):
                self.capture(*answers)
