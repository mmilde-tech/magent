from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import config
from core.mcp_config import external_tool_name, load_mcp_servers
from core.mcp_hub import get_mcp_hub, invalidate_mcp_hub_cache, tool_mcp_status
from core.tool_registry import ToolContext, execute_tool, openai_tool_schemas
from config import PermissionMode


class McpHubTests(unittest.TestCase):
    def setUp(self) -> None:
        invalidate_mcp_hub_cache()

    def tearDown(self) -> None:
        invalidate_mcp_hub_cache()

    def test_load_config(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / ".local-agent").mkdir()
            srv = sys.executable
            script = Path(__file__).resolve().parent / "fixtures" / "mcp_test_server.py"
            (ws / ".local-agent" / "mcp.json").write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            "demo": {
                                "command": srv,
                                "args": [str(script)],
                                "autoApprove": ["echo"],
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            servers, _ = load_mcp_servers(ws)
            self.assertEqual(len(servers), 1)
            self.assertEqual(servers[0].command, srv)

    def test_hub_lists_and_calls_tool(self) -> None:
        prev = config.MCP_ENABLED
        config.MCP_ENABLED = True
        try:
            with tempfile.TemporaryDirectory() as td:
                ws = Path(td)
                (ws / ".local-agent").mkdir()
                srv = sys.executable
                script = Path(__file__).resolve().parent / "fixtures" / "mcp_test_server.py"
                (ws / ".local-agent" / "mcp.json").write_text(
                    json.dumps(
                        {
                            "mcpServers": {
                                "demo": {
                                    "command": srv,
                                    "args": [str(script)],
                                }
                            }
                        }
                    ),
                    encoding="utf-8",
                )
                invalidate_mcp_hub_cache()
                hub = get_mcp_hub(ws)
                ext = external_tool_name("demo", "echo")
                r = hub.call_external(ext, {"message": "hi"})
                self.assertGreaterEqual(len(hub.tools), 1)
                self.assertTrue(r.get("success"))
                self.assertIn("hi", r.get("content", ""))
                hub.close()
        finally:
            config.MCP_ENABLED = prev
            invalidate_mcp_hub_cache()

    def test_schemas_and_execute(self) -> None:
        prev = config.MCP_ENABLED
        config.MCP_ENABLED = True
        try:
            with tempfile.TemporaryDirectory() as td:
                ws = Path(td)
                (ws / ".local-agent").mkdir()
                srv = sys.executable
                script = Path(__file__).resolve().parent / "fixtures" / "mcp_test_server.py"
                (ws / ".local-agent" / "mcp.json").write_text(
                    json.dumps(
                        {
                            "mcpServers": {
                                "demo": {
                                    "command": srv,
                                    "args": [str(script)],
                                }
                            }
                        }
                    ),
                    encoding="utf-8",
                )
                invalidate_mcp_hub_cache()
                names = {
                    s["function"]["name"]
                    for s in openai_tool_schemas(workspace=ws, ask_only=False)
                }
                self.assertIn("mcp_status", names)
                tool_mcp_status(ws)
                names_after = {
                    s["function"]["name"]
                    for s in openai_tool_schemas(workspace=ws, ask_only=False)
                }
                self.assertTrue(any(n.startswith("mcp__demo__") for n in names_after))
                ctx = ToolContext(workspace=ws, permission=PermissionMode.EDIT)
                st = execute_tool("mcp_status", "{}", ctx)
                self.assertTrue(st["success"])
                get_mcp_hub(ws).close()
        finally:
            config.MCP_ENABLED = prev
            invalidate_mcp_hub_cache()


class AgentProfileTests(unittest.TestCase):
    def test_profile_mcp_enable(self) -> None:
        import os

        from core.agent_profile import apply_agent_profile

        prev = config.MCP_ENABLED
        config.MCP_ENABLED = False
        env_key = "MAGENT_MCP"
        had = env_key in os.environ
        old = os.environ.pop(env_key, None)
        try:
            with tempfile.TemporaryDirectory() as td:
                ws = Path(td)
                (ws / ".local-agent").mkdir()
                (ws / ".local-agent" / "magent.profile.yaml").write_text(
                    "mcp:\n  enabled: true\n",
                    encoding="utf-8",
                )
                apply_agent_profile(ws)
                self.assertTrue(config.MCP_ENABLED)
        finally:
            config.MCP_ENABLED = prev
            if had and old is not None:
                os.environ[env_key] = old


if __name__ == "__main__":
    unittest.main()