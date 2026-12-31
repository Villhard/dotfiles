import os
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path


class CodexModifierTest(unittest.TestCase):
    def test_preserve_local_toml_when_managed_values_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            dest = Path(tmp).resolve() / "home"
            template = Path("dot_codex/modify_private_config.toml")
            target = dest / ".codex/config.toml"
            (src / template).parent.mkdir(parents=True)
            (src / template).write_bytes((Path(__file__).resolve().parents[1] / template).read_bytes())
            target.parent.mkdir(parents=True)
            config = Path(tmp) / "chezmoi.toml"
            config.touch()

            def render():
                return subprocess.check_output(
                    ["chezmoi", "-c", str(config), "-S", str(src), "-D", str(dest), "cat", str(target)],
                    env={"HOME": str(dest), "PATH": os.environ["PATH"]}, text=True,
                )

            defaults = render()
            self.assertIn('conversationDetailMode = "STEPS_PROSE"', defaults)
            self.assertIn('approval_policy = "on-request"', defaults)
            self.assertIn("model_context_window = 500000", defaults.splitlines())
            driver = tomllib.loads(defaults)["mcp_servers"]["cua-driver"]
            self.assertEqual(driver["command"], str(dest / ".local/bin/cua-driver"))
            self.assertEqual(driver["args"], ["mcp"])
            local = defaults + '\n# Local runtime\n[runtime]\nz = 1\na = 2\n'
            target.write_text(local)
            self.assertEqual(render(), local)
            target.write_text(local.replace("model_context_window = 500000", "model_context_window = 272000"))
            self.assertIn("model_context_window = 500000", render().splitlines())
            target.write_text(local.replace('approval_policy = "on-request"', 'approval_policy = "never"'))
            repaired = render()
            self.assertIn('approval_policy = "on-request"', repaired)
            self.assertIn('z = 1', repaired)
            self.assertIn('a = 2', repaired)
