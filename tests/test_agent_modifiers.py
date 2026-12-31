import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
SETTINGS_TEMPLATE = REPO / "private_dot_t3/private_userdata/modify_private_settings.json.tmpl"
CLIENT_TEMPLATE = REPO / "private_dot_t3/private_userdata/modify_client-settings.json.tmpl"
MCP_TEMPLATE = REPO / "dot_gemini/config/modify_private_mcp_config.json.tmpl"
TEST_HOME = "/tmp/agent-modifiers-home"

EXPECTED_MANAGED = {
    "favorites": [
        {"provider": "codex", "model": "gpt-6.3-astra"},
        {"provider": "opencode", "model": "opencode-go/deepseek-v4.1-flash"},
        {"provider": "antigravity", "model": "gemini-4-neon"},
        {"provider": "opencode", "model": "subq/subq-savant-latest"},
    ],
    "defaultModelSelection": {
        "instanceId": "antigravity",
        "model": "gemini-4-neon",
        "options": [{"id": "thought_level", "value": "medium"}],
    },
    "fallbackModelSelection": None,
    "textGenerationModelSelection": {
        "instanceId": "opencode",
        "model": "subq/subq-savant-latest",
    },
    "idleCompaction": "onReturn",
    "requireConnectDeviceApproval": True,
    "sidebarAutoSettleKeepPullRequests": True,
    "providerInstances": {
        "antigravity": {"driver": "antigravity", "enabled": True, "usageAccess": "allowed"},
        "opencode": {"driver": "opencode", "enabled": True, "usageAccess": "allowed"},
        "claudeAgent": {"driver": "claudeAgent", "enabled": False},
        "codex": {"driver": "codex", "usageAccess": "allowed"},
        "cursor": {
            "driver": "cursor",
            "displayName": "Grok Build",
            "enabled": False,
            "usageAccess": "allowed",
        },
    },
}

RICH_SETTINGS = {
    "theme": "dark",
    "localOnly": {"nested": [1, 2, 3]},
    "favorites": [{"provider": "local", "model": "local-model"}],
    "defaultModelSelection": {
        "instanceId": "local",
        "model": "local-model",
        "options": [],
    },
    "fallbackModelSelection": {"instanceId": "local", "model": "local-model"},
    "providerInstances": {
        "local": {
            "driver": "openai-compatible",
            "enabled": True,
            "endpoint": "http://localhost:1234",
        },
        "codex": {
            "driver": "codex",
            "usageAccess": "denied",
            "enabled": True,
            "customFlag": {"keep": True},
        },
        "antigravity": {
            "driver": "antigravity",
            "enabled": False,
            "usageAccess": "allowed",
            "extra": "keep",
        },
    },
}

RICH_MCP = {
    "theme": "keep",
    "mcpServers": {
        "other": {
            "command": "/usr/bin/other",
            "args": ["serve", "--stdio"],
            "env": {"TOKEN": "x"},
        },
        "cua-driver": {
            "command": "/old/cua-driver",
            "args": ["old"],
            "timeout": 30,
            "env": {"CUA": "1"},
            "disabled": False,
        },
    },
}


def render_script(template_path, destination):
    source = template_path.read_text(encoding="utf-8")
    rendered = source.replace("{{ .chezmoi.homeDir }}", TEST_HOME)
    if "{{" in rendered or "}}" in rendered:
        raise AssertionError(f"unrendered template markup in {template_path}")
    destination.write_text(rendered, encoding="utf-8")
    return destination


class ModifierTestCase(unittest.TestCase):
    script = None

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.script = render_script(cls.template, Path(tmp.name) / cls.script_name)

    def run_modifier(self, payload):
        return subprocess.run(
            [sys.executable, "-B", str(self.script)],
            input=payload,
            capture_output=True,
            text=True,
        )


class SettingsModifierTest(ModifierTestCase):
    template = SETTINGS_TEMPLATE
    script_name = "modify_settings.py"

    def test_empty_input_produces_managed_defaults(self):
        result = self.run_modifier("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), EXPECTED_MANAGED)

    def test_preserves_local_providers_and_unmanaged_fields(self):
        result = self.run_modifier(json.dumps(RICH_SETTINGS))
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)

        self.assertEqual(data["theme"], "dark")
        self.assertEqual(data["localOnly"], RICH_SETTINGS["localOnly"])
        self.assertEqual(data["favorites"], EXPECTED_MANAGED["favorites"])
        self.assertEqual(
            data["defaultModelSelection"],
            EXPECTED_MANAGED["defaultModelSelection"],
        )
        self.assertEqual(
            data["fallbackModelSelection"],
            EXPECTED_MANAGED["fallbackModelSelection"],
        )
        self.assertEqual(
            data["textGenerationModelSelection"],
            EXPECTED_MANAGED["textGenerationModelSelection"],
        )
        self.assertEqual(data["idleCompaction"], "onReturn")
        self.assertIs(data["requireConnectDeviceApproval"], True)
        self.assertIs(data["sidebarAutoSettleKeepPullRequests"], True)

        providers = data["providerInstances"]
        self.assertEqual(
            providers["local"],
            RICH_SETTINGS["providerInstances"]["local"],
        )
        self.assertEqual(
            providers["codex"],
            {
                "driver": "codex",
                "enabled": True,
                "usageAccess": "allowed",
                "customFlag": {"keep": True},
            },
        )
        self.assertEqual(
            providers["antigravity"],
            {
                "driver": "antigravity",
                "enabled": True,
                "usageAccess": "allowed",
                "extra": "keep",
            },
        )
        self.assertEqual(providers["cursor"], EXPECTED_MANAGED["providerInstances"]["cursor"])
        self.assertEqual(
            providers["claudeAgent"],
            EXPECTED_MANAGED["providerInstances"]["claudeAgent"],
        )
        self.assertEqual(
            providers["opencode"],
            EXPECTED_MANAGED["providerInstances"]["opencode"],
        )
        self.assertEqual(
            set(providers),
            {"local", "codex", "antigravity", "cursor", "claudeAgent", "opencode"},
        )

    def test_idempotent(self):
        first = self.run_modifier(json.dumps(RICH_SETTINGS))
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.run_modifier(first.stdout)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stdout, first.stdout)

    def test_invalid_json_fails(self):
        result = self.run_modifier('{"favorites": [')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.strip())

    def test_non_dict_provider_instances_fails(self):
        result = self.run_modifier(json.dumps({"providerInstances": []}))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("providerInstances", result.stderr)

    def test_non_dict_top_level_fails(self):
        result = self.run_modifier("[]")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.strip())


class ClientSettingsModifierTest(ModifierTestCase):
    template = CLIENT_TEMPLATE
    script_name = "modify_client_settings.py"
    expected = {"toolCallVisibility": "hideSuccessful", "openThreadsAtLastUserMessage": True}

    def test_empty_input_only_sets_chat_preferences(self):
        result = self.run_modifier("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), self.expected)

    def test_preserves_other_preferences_and_is_idempotent(self):
        local = {"language": "ru", "threadDetailsItems": {"context": True}, "chatWidth": "wide"}
        old = dict(local, toolCallVisibility="showAll", openThreadsAtLastUserMessage=False)
        first = self.run_modifier(json.dumps(old))
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(json.loads(first.stdout), {**local, **self.expected})
        second = self.run_modifier(first.stdout)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stdout, first.stdout)

    def test_matching_settings_keep_original_format(self):
        original = json.dumps(self.expected, indent=4) + "\n"
        result = self.run_modifier(original)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, original)

    def test_invalid_input_fails_without_replacing_file(self):
        for raw in ('{"broken":', '[]', 'null'):
            with self.subTest(raw=raw):
                result = self.run_modifier(raw)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")


class McpModifierTest(ModifierTestCase):
    template = MCP_TEMPLATE
    script_name = "modify_mcp_config.py"

    @property
    def expected_command(self):
        return f"{TEST_HOME}/.local/bin/cua-driver"

    def test_empty_input_creates_cua_driver(self):
        result = self.run_modifier("")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            {
                "mcpServers": {
                    "cua-driver": {
                        "command": self.expected_command,
                        "args": ["mcp"],
                    }
                }
            },
        )

    def test_preserves_third_party_servers_and_extra_fields(self):
        result = self.run_modifier(json.dumps(RICH_MCP))
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)

        self.assertEqual(data["theme"], "keep")
        servers = data["mcpServers"]
        self.assertEqual(servers["other"], RICH_MCP["mcpServers"]["other"])
        self.assertEqual(
            servers["cua-driver"],
            {
                "command": self.expected_command,
                "args": ["mcp"],
                "timeout": 30,
                "env": {"CUA": "1"},
                "disabled": False,
            },
        )
        self.assertEqual(set(servers), {"other", "cua-driver"})

    def test_idempotent(self):
        first = self.run_modifier(json.dumps(RICH_MCP))
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.run_modifier(first.stdout)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stdout, first.stdout)

    def test_invalid_json_fails(self):
        result = self.run_modifier('{"mcpServers": {')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.strip())

    def test_non_dict_mcp_servers_fails(self):
        result = self.run_modifier(json.dumps({"mcpServers": []}))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("mcpServers", result.stderr)

    def test_non_dict_cua_driver_entry_fails(self):
        result = self.run_modifier(json.dumps({"mcpServers": {"cua-driver": "broken"}}))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("cua-driver", result.stderr)


if __name__ == "__main__":
    unittest.main()
