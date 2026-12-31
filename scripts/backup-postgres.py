#!/usr/bin/env python3
"""Stage one opted-in Compose database and its explicitly selected, unexpanded configuration."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


HOME = Path.home()
IDENTIFIER = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,62}")
SOCKET = HOME / ".orbstack/run/docker.sock"
DOCKER = ["docker", "--host", f"unix://{SOCKET}"]
PGDATA = "/var/lib/postgresql/data"

# Query only the two non-secret identifiers. Never request the complete container environment.
INSPECT = """{{.Image}}
{{.State.Status}}
{{.State.StartedAt}}
{{.State.FinishedAt}}
{{index .Config.Labels "com.docker.compose.project.working_dir"}}
{{range .Mounts}}{{if eq .Destination "/var/lib/postgresql/data"}}{{println .Name}}{{end}}{{end}}@@
{{range .Config.Env}}{{if or (eq (index (split . "=") 0) "POSTGRES_USER") (eq (index (split . "=") 0) "POSTGRES_DB") (eq (index (split . "=") 0) "PGDATA")}}{{println .}}{{end}}{{end}}"""

# Only the disposable copy can be started. The real volume is mounted read-only.
COLD_DUMP = """
test ! -e "$PGDATA/postmaster.pid"
control=$(LC_ALL=C pg_controldata "$PGDATA")
printf '%s\\n' "$control" | grep -Eq '^Database cluster state: +shut down$'
link=$(find "$PGDATA" -type l -print -quit)
test -z "$link"
cp -a "$PGDATA" /tmp/cluster
pg_ctl -D /tmp/cluster -l /tmp/start.log -w start \\
  -o "-c data_directory=/tmp/cluster -c listen_addresses='' -k /tmp -c archive_mode=off" >/dev/null
trap 'pg_ctl -D /tmp/cluster -m fast -w stop >/dev/null' EXIT
pg_dump -w -Fc -h /tmp -U "$1" -d "$2"
"""


def docker(*args):
    return subprocess.check_output([*DOCKER, *args], text=True, timeout=30).strip()


def sources(plan):
    if (plan.is_symlink() or plan.parent.is_symlink() or not plan.is_file()
            or plan.stat().st_uid != os.getuid() or plan.stat().st_mode & 0o077):
        raise ValueError("use a private, unlinked plan (0600)")
    data = json.loads(plan.read_text())
    for key in ("project", "service", "volume"):
        if not IDENTIFIER.fullmatch(data[key]):
            raise ValueError(f"invalid {key}")
    base = HOME / "svc" / data["project"]
    files = data["files"]
    if not isinstance(files, list) or "compose.yaml" not in files:
        raise ValueError("specify configuration files including compose.yaml")
    for name in files:
        p = Path(name)
        if name not in ("compose.yaml", "configure.py") and not (
            p.parts and p.parts[0] == "monitoring" and p.suffix in (".yaml", ".yml", ".json")
            and all(not part.startswith(".") for part in p.parts)
        ):
            raise ValueError("only launch files and individual monitoring configs are allowed")
    return data, base


def stage_config(base, names, dest):
    for name in names:
        src, dst = base / name, dest / name
        if src.resolve(strict=True) != src or not src.is_file():
            raise ValueError(f"expected regular, unlinked configuration: {name}")
        content = src.read_bytes()
        if name == "compose.yaml":
            # A Compose fallback can contain a password even if .env is excluded.
            content = re.sub(rb"\$\{(\w*(?:PASSWORD|PASS|TOKEN|SECRET|API_KEY))(:?-)[^{}]*\}",
                             rb"${\1:?required}", content)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(content)
    subprocess.run(["gitleaks", "dir", "--redact", "--no-banner", str(dest)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def database(data, base, dest):
    if not SOCKET.is_socket():
        raise ValueError("the local OrbStack socket is unavailable")
    project, service, volume = (data[key] for key in ("project", "service", "volume"))

    def inspect():
        ids = docker("ps", "-aq", "--no-trunc", "--filter", f"label=com.docker.compose.project={project}",
                     "--filter", f"label=com.docker.compose.service={service}").splitlines()
        if len(ids) != 1:
            raise ValueError("expected exactly one local database container")
        return ids[0], docker("inspect", "--type", "container", "--format", INSPECT, ids[0])

    cid, details = inspect()
    facts, env = details.split("@@\n", 1)
    image, status, _, _, workdir, mounted = facts.splitlines()
    values = dict(row.split("=", 1) for row in env.splitlines())
    role, db = values["POSTGRES_USER"], values["POSTGRES_DB"]
    if (workdir != str(base) or mounted != volume or values.get("PGDATA") != PGDATA
            or not IDENTIFIER.fullmatch(role) or not IDENTIFIER.fullmatch(db)):
        raise ValueError("database identity, volume or data directory does not match the plan")
    if status == "running":
        args = ["exec", "--user", "postgres", cid, "pg_dump", "-w", "-Fc",
                "-h", "/var/run/postgresql", "-U", role, "-d", db]
    elif status == "exited":
        if docker("ps", "-q", "--filter", f"volume={volume}"):
            raise ValueError("another running container is using the database volume")
        args = ["run", "--pull=never", "--rm", "--network", "none", "--read-only", "--user", "postgres",
                "--security-opt", "no-new-privileges", "--cap-drop=ALL", "--tmpfs", "/tmp:rw,mode=1777",
                "--mount", f"type=volume,source={volume},target={PGDATA},readonly,volume-nocopy",
                "--entrypoint", "/bin/sh", image, "-euc", COLD_DUMP, "dump", role, db]
    else:
        raise ValueError("database must be running or cleanly stopped")
    with dest.open("xb") as out:
        subprocess.run([*DOCKER, *args], check=True, stdout=out, stderr=subprocess.DEVNULL, timeout=900)
    if inspect() != (cid, details):
        raise ValueError("database container changed during backup")
    # Read the entire archive, not just its table of contents.
    with dest.open("rb") as dump:
        subprocess.run([*DOCKER, "run", "--pull=never", "--rm", "-i", "--network", "none", "--read-only",
                        "--user", "postgres", "--cap-drop=ALL", "--security-opt", "no-new-privileges",
                        "--tmpfs", PGDATA, "--entrypoint", "pg_restore", image, "--file=/dev/null"],
                       stdin=dump, check=True, timeout=900, stderr=subprocess.DEVNULL)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--paths", action="store_true")
    group.add_argument("--stage", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    data, base = sources(args.plan)
    if args.paths:
        for name in data["files"]:
            print(base / name)
        return
    dest = args.stage / data["project"]
    dest.mkdir()
    stage_config(base, data["files"], dest)
    database(data, base, dest / "database.dump")


if __name__ == "__main__":
    try:
        main()
    except subprocess.SubprocessError as exc:
        # Never put command arguments, database contents or credentials in the backup log.
        sys.exit(f"PostgreSQL backup failed: {exc.cmd[0]} ({type(exc).__name__})")
    except (OSError, KeyError, TypeError, ValueError) as exc:
        sys.exit(f"PostgreSQL backup failed: {exc}")
