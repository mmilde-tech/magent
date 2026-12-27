"""Agent-driven MCP setup: mcp_add_server / mcp_test_server, their gates and intent routing."""

from __future__ import annotations

import json
import sys
import threading
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import httpx

from magent.config import PermissionMode
from magent.core import mcp_oauth
from magent.core.intent_signals import user_mcp_setup_turn
from magent.core.internet_gate import network_decision
from magent.core.mcp_config import McpConfigError, find_server
from magent.core.tool_registry import ToolContext, execute_tool, openai_tool_schemas
from magent.security import internet
from magent.security.autonomous import autonomous_tool_decision
from magent.security.confirm import tool_needs_confirmation
from magent.tools.mcp_setup import describe_add, mcp_setup_turn_suffix, spec_from_args
from tests.test_mcp_hub import STDIO, McpTestCase


def _add_args(**extra) -> dict:
    return {"name": "demo", "command": STDIO["command"], "args": STDIO["args"], **extra}


class IntentTests(McpTestCase):
    def test_mcp_requests_are_recognised(self) -> None:
        self.assertTrue(user_mcp_setup_turn("Set up an MCP connection to Figma and test it"))
        self.assertTrue(user_mcp_setup_turn("add the model context protocol server for linear"))
        self.assertFalse(user_mcp_setup_turn("fix the login bug in app.py"))
        # A configured server named together with a connection word, without saying "MCP".
        self.assertTrue(user_mcp_setup_turn("is the linear connection working?", ["linear"]))
        self.assertFalse(user_mcp_setup_turn("rename the linear gradient", ["linear"]))
        self.assertFalse(user_mcp_setup_turn("test the linearity", ["linear"]))

    def test_tools_offered_only_for_setup_turns(self) -> None:
        self.assertNotIn("mcp_add_server", self.tool_names())
        names = self.tool_names(include_mcp_setup=True)
        self.assertTrue({"mcp_add_server", "mcp_test_server", "mcp_status"} <= names)
        ask = self.tool_names(include_mcp_setup=True, agent_ask_mode=True)
        self.assertIn("mcp_test_server", ask)
        self.assertNotIn("mcp_add_server", ask)
        ro = self.tool_names(include_mcp_setup=True, permission=PermissionMode.READ_ONLY)
        self.assertNotIn("mcp_add_server", ro)


class DefinitionTests(McpTestCase):
    def test_spec_from_args(self) -> None:
        name, spec, scope, replace = spec_from_args(
            {"name": "Api", "url": "https://x.example/mcp", "headers": {"Authorization": "Bearer ${TOK}"}}
        )
        self.assertEqual((name, scope, replace), ("Api", "user", False))
        self.assertEqual(spec, {"url": "https://x.example/mcp", "headers": {"Authorization": "Bearer ${TOK}"}})
        _, spec, _, _ = spec_from_args({"name": "a", "command": ["npx", "-y", "pkg"], "env": {"K": "v"}})
        self.assertEqual(spec, {"command": "npx", "args": ["-y", "pkg"], "env": {"K": "v"}})
        for bad in (
            {"name": "x"},
            {"name": "x", "url": "https://a/mcp", "command": "npx"},
            {"name": "x", "url": "file:///etc/passwd"},
            {"name": "x", "url": "https://a/mcp", "env": {"A": "b"}},
            {"name": "x", "command": "npx", "scope": "global"},
        ):
            with self.assertRaises(McpConfigError, msg=bad):
                spec_from_args(bad)

    def test_confirmation_shows_what_runs_and_hides_literal_secrets(self) -> None:
        text = describe_add(
            {"name": "a", "command": "npx", "args": ["-y", "pkg"], "env": {"API_KEY": "sk-abcdef123456", "MODE": "x"}}
        )
        self.assertIn("npx -y pkg", text)
        self.assertNotIn("sk-abcdef123456", text)
        self.assertIn("MODE=x", text)
        self.assertIn("${TOK}", describe_add({"name": "b", "url": "https://a/mcp", "headers": {"Authorization": "${TOK}"}}))


class GateTests(McpTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(internet.reset_override)

    def test_adding_always_asks_and_never_runs_unattended(self) -> None:
        args = json.dumps(_add_args())
        needs, reason, _ = tool_needs_confirmation("mcp_add_server", args, workspace=self.ws)
        self.assertTrue(needs)
        self.assertIn("Starts this program", reason)
        decision = autonomous_tool_decision("mcp_add_server", args, workspace=self.ws, reason=reason)
        self.assertFalse(decision.allow)

    def test_test_call_asks_unless_tool_approved(self) -> None:
        plain = json.dumps({"name": "demo"})
        self.assertFalse(tool_needs_confirmation("mcp_test_server", plain, workspace=self.ws)[0])
        call = json.dumps({"name": "demo", "tool": "echo", "arguments": {"message": "hi"}})
        self.assertTrue(tool_needs_confirmation("mcp_test_server", call, workspace=self.ws)[0])

    def test_internet_switch(self) -> None:
        ctx = SimpleNamespace(web_tainted=False)
        npx = {"name": "f", "command": "npx", "args": ["-y", "some-mcp"]}
        remote = {"name": "r", "url": "https://mcp.example.com/mcp"}
        local = {"name": "l", "url": "http://127.0.0.1:3845/mcp"}
        internet.set_mode("off", persist=False)
        self.assertEqual(network_decision("mcp_add_server", npx, ctx, self.ws).action, "block")
        self.assertEqual(network_decision("mcp_add_server", remote, ctx, self.ws).action, "block")
        self.assertIsNone(network_decision("mcp_add_server", local, ctx, self.ws))
        self.assertIsNone(network_decision("mcp_add_server", _add_args(), ctx, self.ws))
        internet.set_mode("ask", persist=False)
        self.assertEqual(network_decision("mcp_add_server", npx, ctx, self.ws).action, "confirm")

    def test_ask_mode_cannot_add(self) -> None:
        ctx = ToolContext(workspace=self.ws, permission=PermissionMode.EDIT, agent_ask_mode=True)
        result = execute_tool("mcp_add_server", json.dumps(_add_args()), ctx)
        self.assertFalse(result["success"])
        with self.assertRaises(McpConfigError):
            find_server(self.ws, "demo")


class RunTests(McpTestCase):
    def ctx(self) -> ToolContext:
        return ToolContext(workspace=self.ws, permission=PermissionMode.EDIT)

    def test_add_connects_lists_tools_and_test_call_works(self) -> None:
        ctx = self.ctx()
        result = execute_tool("mcp_add_server", json.dumps(_add_args()), ctx)
        self.assertTrue(result["success"], result)
        self.assertEqual(result["status"], "connected")
        self.assertEqual([t["name"] for t in result["tools"]], ["echo"])
        self.assertIn("saved", result)
        self.assertEqual(ctx.mcp_calls_ok, 1)

        again = execute_tool("mcp_add_server", json.dumps(_add_args()), ctx)
        self.assertFalse(again["success"])
        self.assertIn("replace=true", again["error"])

        call = {"name": "demo", "tool": "echo", "arguments": {"message": "ping"}}
        tested = execute_tool("mcp_test_server", json.dumps(call), ctx)
        self.assertTrue(tested["success"], tested)
        self.assertIn("ping", tested["test_call"]["output"])

        missing = execute_tool("mcp_test_server", json.dumps({"name": "demo", "tool": "nope"}), ctx)
        self.assertFalse(missing["success"])

    def test_replace_fixes_a_broken_server(self) -> None:
        ctx = self.ctx()
        broken = {"name": "demo", "command": sys.executable, "args": ["-c", "import sys; sys.exit('missing API key')"]}
        result = execute_tool("mcp_add_server", json.dumps(broken), ctx)
        self.assertFalse(result["success"])
        self.assertIn("missing API key", result["error"])
        self.assertIn("hint", result)
        fixed = execute_tool("mcp_add_server", json.dumps(_add_args(replace=True)), ctx)
        self.assertTrue(fixed["success"], fixed)

    def test_unknown_server(self) -> None:
        result = execute_tool("mcp_test_server", json.dumps({"name": "ghost"}), self.ctx())
        self.assertFalse(result["success"])
        self.assertIn("ghost", result["error"])


class SignInTests(McpTestCase):
    def test_sign_in_then_test_again_connects(self) -> None:
        srv = self.serve(oauth=True)
        opened: list[str] = []
        login = mcp_oauth.login
        patch = mock.patch.object(mcp_oauth, "login", lambda *a, **k: login(*a, **k, open_browser=opened.append))
        patch.start()
        self.addCleanup(patch.stop)
        ctx = ToolContext(workspace=self.ws, permission=PermissionMode.EDIT)

        first = execute_tool("mcp_add_server", json.dumps({"name": "web", "url": f"{srv.base}/mcp"}), ctx)
        self.assertFalse(first["success"])
        self.assertEqual(first["status"], "authorizing")
        self.assertEqual(first["auth_url"], opened[0])

        # The user finishes signing in while the second test waits.
        q = {k: v[0] for k, v in parse_qs(urlsplit(opened[0]).query).items()}
        threading.Timer(0.5, lambda: httpx.get(q["redirect_uri"], params={"code": "good", "state": q["state"]})).start()
        second = execute_tool("mcp_test_server", json.dumps({"name": "web", "tool": "find", "arguments": {"q": "a"}}), ctx)
        self.assertTrue(second["success"], second)
        self.assertTrue(second["test_call"]["success"])


class SuffixTests(McpTestCase):
    def test_suffix_follows_internet_and_permission(self) -> None:
        self.addCleanup(internet.reset_override)
        self.assertIn("web_search", mcp_setup_turn_suffix(can_add=True, can_search=True))
        internet.set_mode("off", persist=False)
        off = mcp_setup_turn_suffix(can_add=False, can_search=False)
        self.assertIn("Internet is off", off)
        self.assertIn("/act", off)
