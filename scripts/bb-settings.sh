#!/usr/bin/env bash
# Shared by chezmoi and dotfiles-doctor. Only an explicit --apply can write.
set -euo pipefail

if [[ $# != 1 || ( $1 != --check && $1 != --apply ) ]]; then
  echo "Usage: bash bb-settings.sh --check|--apply" >&2
  exit 2
fi
mode=$1

if ! command -v bb >/dev/null 2>&1; then
  echo "skipped: bb not installed"
  exit 0
fi

if ! config_json=$(bb settings show --json 2>/dev/null); then
  echo "skipped: bb server not running"
  exit 0
fi

python3 - "$mode" "$HOME/.bb/theme/mono/theme.css" <<'PY' "$config_json"
import json
import subprocess
import sys
from pathlib import Path

mode, theme_css_path, raw_json = sys.argv[1], sys.argv[2], sys.argv[3]
try:
    config = json.loads(raw_json)
except json.JSONDecodeError as exc:
    sys.exit(f"bb-settings: invalid JSON from bb settings show: {exc}")

GENERAL = {
    "defaultProviderId": "acp-antigravity",
    "providerOrder": ["acp-antigravity", "codex", "acp-opencode"],
    "confirmThreadArchive": False,
    "telemetryEnabled": False,
}

KEYBINDINGS = [
    ("sidebar.toggle", "Mod+B", {"key": "b", "mod": True, "meta": False, "control": False, "alt": False, "shift": False}),
    ("thread.next", "Control+J", {"key": "j", "mod": False, "meta": False, "control": True, "alt": False, "shift": False}),
    ("thread.previous", "Control+K", {"key": "k", "mod": False, "meta": False, "control": True, "alt": False, "shift": False}),
]


def norm_shortcut(sc):
    if not isinstance(sc, dict):
        return None
    return {
        "key": str(sc.get("key", "")).lower(),
        "mod": bool(sc.get("mod", False)),
        "meta": bool(sc.get("meta", False)),
        "control": bool(sc.get("control", False)),
        "alt": bool(sc.get("alt", False)),
        "shift": bool(sc.get("shift", False)),
    }


def find_override(cfg, command):
    for entry in cfg.get("keybindingOverrides") or []:
        if entry.get("command") == command and not entry.get("platform"):
            return norm_shortcut(entry.get("shortcut"))
    return None


def compute_drift(cfg):
    diffs = []
    if Path(theme_css_path).is_file():
        theme_id = (cfg.get("appearance") or {}).get("themeId")
        if theme_id != "mono":
            diffs.append(("theme", "mono", ["bb", "theme", "set", "mono"]))
    general = cfg.get("generalSettings") or {}
    for key, expected in GENERAL.items():
        if general.get(key) != expected:
            if isinstance(expected, bool):
                arg = "true" if expected else "false"
            elif isinstance(expected, (list, dict)):
                arg = json.dumps(expected, separators=(",", ":"))
            else:
                arg = str(expected)
            diffs.append((f"general.{key}", expected, ["bb", "settings", "general", key, arg]))
    for cmd, label, expected_sc in KEYBINDINGS:
        if find_override(cfg, cmd) != expected_sc:
            diffs.append((f"keyboard.{cmd}", label, ["bb", "settings", "keyboard", "set", cmd, label]))
    return diffs


diffs = compute_drift(config)
if not diffs:
    sys.exit(0)

if mode == "--check":
    for name, expected, _ in diffs:
        print(f"bb {name}: expected {expected}")
    sys.exit(1)

for _, _, argv in diffs:
    subprocess.run(argv, check=True, stdout=subprocess.DEVNULL)

fresh = json.loads(subprocess.check_output(["bb", "settings", "show", "--json"], text=True))
remaining = compute_drift(fresh)
if remaining:
    names = ", ".join(name for name, _, _ in remaining)
    sys.exit(f"bb-settings: could not verify {names}")
PY
