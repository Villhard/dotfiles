#!/usr/bin/env python3
"""Safely merge allowlisted local API keys into ~/.t3/service.env on a remote VPS."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ALLOWLIST = (
    ("OPENROUTER_API_KEY", "openrouter_api_key"),
    ("SUBQAI_API_KEY", "subqai_api_key"),
    ("REFUSELESS_API_KEY", "refuseless_api_key"),
)

REMOTE_MERGE_SCRIPT = r"""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path

ALLOWED = {"OPENROUTER_API_KEY", "SUBQAI_API_KEY", "REFUSELESS_API_KEY"}
KEY_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")

def format_dotenv_value(value):
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    if any(ch.isspace() or ch in '#"\'\\$' for ch in value):
        return f'"{escaped}"'
    return value

payload = json.load(sys.stdin)
if not isinstance(payload, dict) or not payload:
    raise SystemExit("remote: payload must be a non-empty JSON object")

cleaned = {}
for k, v in payload.items():
    if k not in ALLOWED:
        raise SystemExit(f"remote: key not allowed: {k}")
    if not isinstance(v, str) or not v or "\x00" in v or "\n" in v or "\r" in v:
        raise SystemExit(f"remote: invalid value for {k}")
    cleaned[k] = v

os.umask(0o077)
t3_dir = Path.home() / ".t3"
t3_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
os.chmod(t3_dir, 0o700)
env_path = t3_dir / "service.env"

existing_lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
kept = []
for line in existing_lines:
    m = KEY_RE.match(line)
    if m and m.group(1) in cleaned:
        continue
    kept.append(line)

for k in sorted(cleaned):
    kept.append(f"{k}={format_dotenv_value(cleaned[k])}")

content = "\n".join(kept) + "\n"
fd, tmp_name = tempfile.mkstemp(dir=str(t3_dir), prefix=".service.env.")
try:
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(content)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp_name, env_path)
except Exception:
    try:
        os.unlink(tmp_name)
    except OSError:
        pass
    raise

t3_bin = os.environ.get("T3_BIN") or str(Path.home() / ".local/bin/t3")
res = subprocess.run([t3_bin, "service", "restart"], check=False)
if res.returncode != 0:
    print(
        f"Updated {env_path} (0600), but `{t3_bin} service restart` exited with {res.returncode}.",
        file=sys.stderr,
    )
    raise SystemExit(2)

print(f"Updated {env_path} ({len(cleaned)} key(s)) and restarted T3 service.")
""".strip()


def load_local_keys(secrets_dir: Path) -> dict[str, str]:
    keys: dict[str, str] = {}
    for env_name, filename in ALLOWLIST:
        path = secrets_dir / filename
        if not path.exists():
            continue
        raw = path.read_text(encoding="utf-8")
        value = raw[:-1] if raw.endswith("\n") else raw
        if not value:
            raise ValueError(f"{path.name}: empty secret value")
        if "\x00" in value or "\n" in value or "\r" in value:
            raise ValueError(f"{path.name}: secret contains forbidden NUL or newline")
        keys[env_name] = value
    if not keys:
        names = ", ".join(fn for _, fn in ALLOWLIST)
        raise ValueError(f"no allowlisted key files found in {secrets_dir} ({names})")
    return keys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Merge allowlisted API keys from ~/.config/secrets/ into remote ~/.t3/service.env."
    )
    parser.add_argument("target", help="SSH destination, e.g. dev@vps")
    parser.add_argument(
        "--secrets-dir",
        type=Path,
        default=Path.home() / ".config/secrets",
        help="Local secrets directory containing per-key files (default: ~/.config/secrets)",
    )
    args = parser.parse_args(argv)

    try:
        keys = load_local_keys(args.secrets_dir)
    except ValueError as exc:
        print(f"push-vps-keys: {exc}", file=sys.stderr)
        return 1

    ssh_bin = os.environ.get("PUSH_VPS_KEYS_SSH", "ssh")
    payload = json.dumps(keys)
    proc = subprocess.run(
        [ssh_bin, args.target, "python3", "-c", REMOTE_MERGE_SCRIPT],
        input=payload,
        text=True,
        check=False,
    )
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
