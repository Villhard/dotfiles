"""Use a fake bb CLI. No live bb server is touched."""
from pathlib import Path
import json
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/bb-settings.sh"


class BbSettingsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "home"
        self.home.mkdir()
        (self.home / ".bb/theme/mono").mkdir(parents=True)
        (self.home / ".bb/theme/mono/theme.css").write_text(":root{}\n")
        self.tools = self.home / "bin"
        self.tools.mkdir()
        self.state = self.home / "state.json"
        self.writes = self.home / "writes.log"
        self.writes.touch()
        self.state.write_text(json.dumps({
            "appearance": {"themeId": "default"},
            "generalSettings": {
                "defaultProviderId": None,
                "providerOrder": [],
                "confirmThreadArchive": True,
                "telemetryEnabled": True,
            },
            "keybindingOverrides": [],
        }))
        fake_bb = self.tools / "bb"
        fake_bb.write_text("""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

if os.getenv("FAKE_BB_DOWN") == "1":
    sys.exit(1)

state_path = Path(os.environ["HOME"]) / "state.json"
writes_path = Path(os.environ["HOME"]) / "writes.log"
state = json.loads(state_path.read_text())
args = sys.argv[1:]

if args == ["settings", "show", "--json"]:
    print(json.dumps(state))
    sys.exit(0)

with writes_path.open("a") as fh:
    fh.write(" ".join(args) + "\\n")

if args[:2] == ["theme", "set"]:
    state["appearance"]["themeId"] = args[2]
elif args[:2] == ["settings", "general"]:
    key, raw = args[2], args[3]
    if raw == "true":
        val = True
    elif raw == "false":
        val = False
    elif raw.startswith("["):
        val = json.loads(raw)
    else:
        val = raw
    state["generalSettings"][key] = val
elif args[:3] == ["settings", "keyboard", "set"]:
    cmd, shortcut = args[3], args[4]
    parts = shortcut.split("+")
    key = parts[-1]
    mods = {p.lower() for p in parts[:-1]}
    sc = {
        "key": key,
        "mod": "mod" in mods,
        "meta": "meta" in mods,
        "control": "control" in mods,
        "alt": "alt" in mods,
        "shift": "shift" in mods,
    }
    overrides = [e for e in state["keybindingOverrides"] if e.get("command") != cmd]
    overrides.append({"command": cmd, "shortcut": sc})
    state["keybindingOverrides"] = overrides
else:
    sys.exit(f"unexpected args: {args}")

state_path.write_text(json.dumps(state))
""")
        fake_bb.chmod(0o755)
        self.env = {"HOME": str(self.home), "PATH": f"{self.tools}:/usr/bin:/bin"}

    def invoke(self, mode, expected=0, extra_env=None):
        env = dict(self.env)
        if extra_env:
            env.update(extra_env)
        result = subprocess.run(
            ["/bin/bash", SCRIPT, mode],
            capture_output=True,
            text=True,
            env=env,
            cwd=self.home,
            timeout=10,
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, expected, output)
        return output

    def test_check_is_read_only_and_apply_is_idempotent(self):
        report = self.invoke("--check", 1)
        self.assertIn("bb theme: expected mono", report)
        self.assertIn("bb general.defaultProviderId", report)
        self.assertIn("bb keyboard.sidebar.toggle", report)
        self.assertEqual(self.writes.read_text(), "")

        self.invoke("--apply", 0)
        first_writes = self.writes.read_text().splitlines()
        self.assertEqual(len(first_writes), 8)

        self.writes.write_text("")
        self.invoke("--check", 0)
        self.invoke("--apply", 0)
        self.assertEqual(self.writes.read_text(), "")

    def test_skips_when_bb_server_is_down(self):
        out = self.invoke("--check", 0, {"FAKE_BB_DOWN": "1"})
        self.assertIn("skipped:", out)
        out = self.invoke("--apply", 0, {"FAKE_BB_DOWN": "1"})
        self.assertIn("skipped:", out)

    def test_invalid_usage_exits_two(self):
        self.assertIn("Usage:", self.invoke("--unknown", 2))
        self.assertEqual(self.writes.read_text(), "")
