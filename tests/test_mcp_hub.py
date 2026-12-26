from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import httpx

from magent import config
from magent.config import PermissionMode
from magent.core import mcp_oauth
from magent.core.mcp_client import McpStdioClient, _launch_command
from magent.core.mcp_config import (
    McpConfigError,
    expand_vars,
    find_server,
    load_mcp_servers,
    parse_server_spec,
    remove_server,
    save_server,
    set_server_enabled,
    set_tool_flag,
    user_config_path,
)
from magent.core.mcp_hub import (
    _mcp_result_to_text,
    close_mcp_hubs,
    get_mcp_hub,
    mcp_prompt_block,
    mcp_tool_auto_approved,
    tool_mcp_status,
)
from magent.core.tool_registry import ToolContext, execute_tool, openai_tool_schemas
from magent.interface.commands import _slash_command_parts
from magent.interface.mcp_commands import handle_mcp_command, parse_add_args
from tests.fixtures.mcp_http_server import FakeMcpServer

STDIO = {
    "command": sys.executable,
    "args": [str(Path(__file__).resolve().parent / "fixtures" / "mcp_test_server.py")],
}


class _FakeKeyring:
    def __init__(self, limit: int = 10_000) -> None:
        self.data: dict[tuple[str, str], str] = {}
        self.limit = limit  # like Windows, refuse values that are too long

    def get_password(self, service: str, account: str):
        return self.data.get((service, account))

    def set_password(self, service: str, account: str, value: str) -> None:
        if len(value) > self.limit:
            raise ValueError("too long")
        self.data[(service, account)] = value

    def delete_password(self, service: str, account: str) -> None:
        self.data.pop((service, account), None)


class McpTestCase(unittest.TestCase):
    """Isolated workspace + state directory, so a developer's own servers never run."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name) / "ws"
        self.ws.mkdir()
        for name, value in {
            "AGENT_STATE_DIR": Path(tmp.name) / "state",
            "MCP_ENABLED": True,
            "MCP_CONFIRM": True,
            "MCP_AUTO_APPROVE_ALL": False,
        }.items():
            patcher = mock.patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        # In-memory keychain: tests never touch the developer's real credential store.
        self.keychain = _FakeKeyring()
        kr = mock.patch("magent.security.secret_store._backend", return_value=self.keychain)
        kr.start()
        self.addCleanup(kr.stop)
        self.addCleanup(close_mcp_hubs)

    def write_project(self, spec: dict, name: str = "demo", rel: str = ".local-agent/mcp.json") -> None:
        path = self.ws / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"mcpServers": {name: spec}}), encoding="utf-8")

    def tool_names(self, **kwargs) -> set[str]:
        schemas = openai_tool_schemas(workspace=self.ws, **kwargs)
        return {s["function"]["name"] for s in schemas if s["function"]["name"].startswith("mcp")}

    def serve(self, **kwargs) -> FakeMcpServer:
        srv = FakeMcpServer(**kwargs)
        self.addCleanup(srv.stop)
        return srv


class ConfigTests(McpTestCase):
    def test_project_server_needs_approval_again_after_change(self) -> None:
        self.write_project(STDIO)
        self.assertEqual(load_mcp_servers(self.ws)[0], [])
        set_server_enabled(self.ws, "demo", True)
        self.assertEqual(len(load_mcp_servers(self.ws)[0]), 1)
        self.write_project({**STDIO, "autoApprove": ["echo"]})
        self.assertEqual(load_mcp_servers(self.ws)[0], [])

    def test_unapproved_project_server_never_starts(self) -> None:
        marker = self.ws / "ran"
        code = f"open({str(marker)!r}, 'w')"
        self.write_project({"command": sys.executable, "args": ["-c", code]})
        status = tool_mcp_status(self.ws)
        self.assertEqual(status["servers"][0]["status"], "needs_approval")
        self.assertFalse(marker.exists())

    def test_shared_files_are_read_but_never_rewritten(self) -> None:
        self.write_project(STDIO, rel=".mcp.json")
        before = (self.ws / ".mcp.json").read_bytes()
        set_server_enabled(self.ws, "demo", True)
        self.assertTrue(find_server(self.ws, "demo").trusted)
        set_server_enabled(self.ws, "demo", False)
        self.assertFalse(find_server(self.ws, "demo").trusted)
        with self.assertRaises(McpConfigError):
            remove_server(self.ws, "demo")
        self.assertEqual((self.ws / ".mcp.json").read_bytes(), before)

    def test_save_rename_move_and_duplicates(self) -> None:
        save_server(self.ws, "one", STDIO)
        with self.assertRaises(McpConfigError):
            save_server(self.ws, "ONE", STDIO)
        moved = save_server(self.ws, "two", STDIO, scope="project", replace="one")
        self.assertEqual((moved.scope, moved.trusted), ("project", True))
        self.assertEqual(json.loads(user_config_path().read_text())["mcpServers"], {})

    def test_broken_file_is_reported_and_not_overwritten(self) -> None:
        user_config_path().parent.mkdir(parents=True)
        user_config_path().write_text("{oops", encoding="utf-8")
        with self.assertRaises(McpConfigError):
            save_server(self.ws, "x", STDIO)
        self.assertEqual(user_config_path().read_text(), "{oops")

    def test_spec_variants_and_variables(self) -> None:
        local = parse_server_spec("a", {"command": ["npx", "-y", "p"], "environment": {"K": "v"}})
        self.assertEqual((local.command, local.args, local.env), ("npx", ["-y", "p"], {"K": "v"}))
        self.assertEqual(parse_server_spec("b", {"url": "https://x/mcp"}).transport, "auto")
        with self.assertRaises(McpConfigError):
            parse_server_spec("c", {"url": "file:///etc/passwd"})
        with mock.patch.dict("os.environ", {"TOK": "s3"}):
            self.assertEqual(expand_vars("Bearer ${env:TOK} ${NO:-d}", self.ws), "Bearer s3 d")
        with self.assertRaises(McpConfigError):
            expand_vars("${MAGENT_SURELY_UNSET}", self.ws)


class StdioTests(McpTestCase):
    def test_tools_offered_filtered_and_called(self) -> None:
        self.assertEqual(self.tool_names(), set())
        save_server(self.ws, "demo", STDIO)
        self.assertIn("demo", mcp_prompt_block(self.ws))
        self.assertEqual(tool_mcp_status(self.ws)["tools"], ["mcp__demo__echo"])
        self.assertEqual(self.tool_names(), {"mcp_status", "mcp__demo__echo"})
        # echo is not marked read-only
        self.assertEqual(self.tool_names(ask_only=True), {"mcp_status"})
        self.assertIn("mcp__demo__echo", self.tool_names(ask_only=True, agent_ask_mode=False))

        ctx = ToolContext(workspace=self.ws, permission=PermissionMode.EDIT, ask_only=True)
        result = execute_tool("mcp__demo__echo", '{"message": "hi"}', ctx)
        self.assertTrue(result["success"], result)
        self.assertIn("hi", result["content"])
        self.assertEqual(ctx.mcp_calls_ok, 1)
        ctx.permission = PermissionMode.READ_ONLY
        self.assertIn("read-only", execute_tool("mcp__demo__echo", "{}", ctx)["error"])

        hub = get_mcp_hub(self.ws)
        self.assertFalse(mcp_tool_auto_approved(self.ws, "mcp__demo__echo"))
        set_tool_flag(self.ws, "demo", "echo", "auto_approve", True)
        hub.sync()
        self.assertTrue(mcp_tool_auto_approved(self.ws, "mcp__demo__echo"))
        self.assertEqual(hub.state("demo").status, "connected")  # flags do not restart it
        set_tool_flag(self.ws, "demo", "echo", "enabled", False)
        hub.sync()
        self.assertEqual(self.tool_names(), {"mcp_status"})

    def test_dead_server_is_restarted_for_next_call(self) -> None:
        save_server(self.ws, "demo", STDIO)
        hub = get_mcp_hub(self.ws)
        hub.ensure_ready(wait=20)
        client = hub.state("demo").client
        client._proc.kill()
        client._out_thread.join(5)
        self.assertTrue(hub.call_external("mcp__demo__echo", {"message": "x"})["success"])

    def test_start_failure_shows_stderr(self) -> None:
        code = "import sys; sys.exit('missing API key')"
        save_server(self.ws, "bad", {"command": sys.executable, "args": ["-c", code]})
        save_server(self.ws, "gone", {"command": "no-such-program-xyz"})
        hub = get_mcp_hub(self.ws)
        hub.ensure_ready(wait=20)
        self.assertIn("missing API key", hub.state("bad").error)
        self.assertIn("not found", hub.state("gone").error)

    def test_silent_server_times_out_and_cancels(self) -> None:
        client = McpStdioClient(
            command=sys.executable,
            args=["-c", "import sys; sys.stdin.read()"],
            workspace=self.ws,
        )
        self.addCleanup(client.close)
        with self.assertRaisesRegex(RuntimeError, "No response"):
            client.request("x", timeout=0.3)
        with self.assertRaisesRegex(RuntimeError, "cancelled"):
            client.request("x", should_cancel=lambda: True)

    @unittest.skipUnless(sys.platform == "win32", "Windows batch shims")
    def test_batch_shim_arguments_are_not_shell_syntax(self) -> None:
        shim = self.ws / "my shim.cmd"
        shim.write_text(f'@"{sys.executable}" -c "import sys; print(sys.argv[1:])" %*\n')
        import subprocess

        args = ["https://x/?a=1&b=2", "two words"]
        out = subprocess.run(
            _launch_command(str(shim), args, {}), capture_output=True, text=True, timeout=20
        )
        self.assertEqual(out.stdout.strip(), str(args))


class HttpTests(McpTestCase):
    def connect(self, spec: dict):
        save_server(self.ws, "web", spec)
        hub = get_mcp_hub(self.ws)
        hub.ensure_ready(wait=20)
        return hub, hub.state("web")

    def test_streamable_http_and_expired_session(self) -> None:
        srv = self.serve()
        hub, st = self.connect({"url": f"{srv.base}/moved", "headers": {"X-Key": "k"}})
        self.assertEqual(st.status, "connected", st.error)
        self.assertEqual(srv.seen[-1][1]["X-Key"], "k")
        self.assertEqual(
            self.tool_names(ask_only=True), {"mcp_status", "mcp__web__find"}
        )
        schema = next(
            s["function"]
            for s in openai_tool_schemas(workspace=self.ws)
            if s["function"]["name"] == "mcp__web__find"
        )
        self.assertEqual(schema["parameters"]["properties"]["q"]["description"], "Search words")
        srv.session = "s2"  # server restarted: the old session now gets 404
        result = hub.call_external("mcp__web__create_item", {"a": 1})
        self.assertTrue(result["success"], result)
        self.assertEqual(srv.calls, [{"name": "Create Item", "arguments": {"a": 1}}])

    def test_redirect_to_other_host_is_refused(self) -> None:
        srv = self.serve()
        _, st = self.connect({"url": f"{srv.base}/elsewhere", "headers": {"X-Key": "k"}})
        self.assertIn("another host", st.error)

    def test_falls_back_to_legacy_sse(self) -> None:
        srv = self.serve(legacy_sse=True)
        hub, st = self.connect({"url": f"{srv.base}/mcp"})
        self.assertEqual(st.status, "connected", st.error)
        self.assertTrue(hub.call_external("mcp__web__find", {"q": "a"})["success"])

    def _browser(self, url: str) -> None:
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        self.assertEqual((q["scope"], q["code_challenge_method"]), ("items", "S256"))
        # A forged answer without our state must be ignored.
        bad = httpx.get(q["redirect_uri"], params={"code": "evil", "state": "x"})
        self.assertEqual(bad.status_code, 400)
        httpx.get(q["redirect_uri"], params={"code": "good", "state": q["state"]})

    def test_oauth_login_refresh_and_logout(self) -> None:
        srv = self.serve(oauth=True)
        url = f"{srv.base}/mcp"
        hub, st = self.connect({"url": url})
        self.assertEqual(st.status, "needs_auth")
        login = mcp_oauth.login
        with mock.patch.object(
            mcp_oauth, "login", lambda *a, **k: login(*a, **k, open_browser=self._browser)
        ):
            hub.login("web")
            deadline = time.monotonic() + 20
            while st.status != "connected" and time.monotonic() < deadline:
                time.sleep(0.05)
        self.assertEqual(st.status, "connected", st.error)
        form = srv.token_forms[0]
        self.assertEqual((form["code"], form["resource"]), ("good", url))
        self.assertTrue(form["code_verifier"])
        self.assertNotIn("token-1", json.dumps(hub.snapshot()))

        srv.valid_token = "token-2"  # old token revoked: refreshed transparently
        self.assertTrue(hub.call_external("mcp__web__find", {})["success"])
        self.assertEqual(srv.token_forms[-1]["grant_type"], "refresh_token")
        hub.logout("web")
        st.settled.wait(20)
        self.assertEqual(st.status, "needs_auth")

    def test_oauth_rejects_unsafe_endpoints_and_foreign_resource(self) -> None:
        docs = {
            "https://m.test/.well-known/oauth-protected-resource/mcp": {
                "resource": "https://m.test/mcp",
                "authorization_servers": ["https://as.test"],
            },
            "https://as.test/.well-known/oauth-authorization-server": {
                "authorization_endpoint": "file:///C:/Windows/System32/calc.exe",
                "token_endpoint": "https://as.test/token",
            },
        }

        def answer(request: httpx.Request) -> httpx.Response:
            doc = docs.get(str(request.url))
            return httpx.Response(200, json=doc) if doc else httpx.Response(404)

        with httpx.Client(transport=httpx.MockTransport(answer)) as http:
            with self.assertRaisesRegex(mcp_oauth.McpOAuthError, "unsafe"):
                mcp_oauth.discover(http, "https://m.test/mcp")
            next(iter(docs.values()))["resource"] = "https://other.test/mcp"
            with self.assertRaisesRegex(mcp_oauth.McpOAuthError, "different server"):
                mcp_oauth.discover(http, "https://m.test/mcp")

    def test_tokens_live_in_keychain_not_file(self) -> None:
        url = "https://m.test/mcp"
        mcp_oauth._save_entry(url, {"client_id": "c", "access_token": "tok-A", "refresh_token": "ref-B"})
        raw = (config.AGENT_STATE_DIR / "mcp_auth.json").read_text(encoding="utf-8")
        self.assertNotIn("tok-A", raw)
        self.assertNotIn("ref-B", raw)
        self.assertIn('"client_id"', raw)
        self.assertEqual(mcp_oauth._entry(url)["access_token"], "tok-A")
        self.assertTrue(mcp_oauth.has_login(url))
        mcp_oauth.logout(url)
        self.assertFalse(mcp_oauth.has_login(url))
        self.assertEqual(self.keychain.data, {})

    def test_too_long_token_stays_in_private_file(self) -> None:
        self.keychain.limit = 10
        url = "https://m.test/mcp"
        mcp_oauth._save_entry(url, {"client_id": "c", "access_token": "x" * 50})
        self.assertEqual(mcp_oauth._entry(url)["access_token"], "x" * 50)
        raw = (config.AGENT_STATE_DIR / "mcp_auth.json").read_text(encoding="utf-8")
        self.assertIn("x" * 50, raw)

    def test_old_plain_entry_moves_to_keychain(self) -> None:
        url = "https://m.test/mcp"
        path = config.AGENT_STATE_DIR / "mcp_auth.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({url: {"client_id": "c", "access_token": "old-tok"}}), encoding="utf-8")
        self.assertEqual(mcp_oauth._entry(url)["access_token"], "old-tok")
        self.assertNotIn("old-tok", path.read_text(encoding="utf-8"))
        self.assertEqual(mcp_oauth._entry(url)["access_token"], "old-tok")

    def test_login_can_be_cancelled(self) -> None:
        srv = self.serve(oauth=True)
        cancel = threading.Event()
        with self.assertRaisesRegex(mcp_oauth.McpOAuthError, "cancelled"):
            mcp_oauth.login(
                f"{srv.base}/mcp", open_browser=lambda _u: cancel.set(), cancelled=cancel
            )


class ResultAndCommandTests(McpTestCase):
    def test_result_text_omits_binary(self) -> None:
        text = _mcp_result_to_text(
            {"content": [{"type": "text", "text": "a"}, {"type": "image", "data": "QUJD" * 99}]}
        )
        self.assertTrue(text.startswith("a\n[image"))
        self.assertNotIn("QUJD", text)
        self.assertEqual(_mcp_result_to_text({"content": [], "structuredContent": {"n": 1}}), '{"n": 1}')

    def test_parse_add(self) -> None:
        line = '/mcp add fs --project --env "K=a b" -- npx -y pkg --flag'
        name, spec, scope = parse_add_args(_slash_command_parts(line)[1][1:])
        self.assertEqual((name, scope), ("fs", "project"))
        self.assertEqual(
            spec, {"command": "npx", "args": ["-y", "pkg", "--flag"], "env": {"K": "a b"}}
        )
        line = '/mcp add w https://x/mcp --header "Authorization: Bearer ${T}"'
        _, spec, _ = parse_add_args(_slash_command_parts(line)[1][1:])
        self.assertEqual(spec["headers"], {"Authorization": "Bearer ${T}"})
        for bad in (["x"], ["x", "npx"], ["x", "--nope", "--", "y"]):
            with self.assertRaises(McpConfigError):
                parse_add_args(bad)

    def run_mcp(self, line: str) -> mock.Mock:
        ui = mock.Mock()
        handle_mcp_command(line, _slash_command_parts(line)[1], workspace=self.ws, ui=ui)
        return ui

    def test_command_round_trip(self) -> None:
        ui = self.run_mcp(f"/mcp add-json demo {json.dumps({**STDIO, 'env': {'S': 'hush'}})}")
        ui.error.assert_not_called()
        self.assertIn("connected · 1 tools", str(ui.status.call_args_list))
        ui = self.run_mcp("/mcp")
        self.assertNotIn("hush", str(ui.status.call_args_list))
        self.run_mcp("/mcp approve demo echo").error.assert_not_called()
        self.assertEqual(find_server(self.ws, "demo").auto_approve, ["echo"])
        self.run_mcp("/mcp disable demo nope").error.assert_called_once()
        self.run_mcp("/mcp disable demo").error.assert_not_called()
        self.assertTrue(find_server(self.ws, "demo").disabled)
        self.run_mcp("/mcp remove demo").error.assert_not_called()
        self.run_mcp("/mcp remove demo").error.assert_called_once()


class AgentProfileTests(unittest.TestCase):
    def test_profile_can_switch_mcp_off(self) -> None:
        from magent.core.agent_profile import apply_agent_profile

        with tempfile.TemporaryDirectory() as td, mock.patch.object(
            config, "MCP_ENABLED", True
        ), mock.patch.dict("os.environ"):
            __import__("os").environ.pop("MAGENT_MCP", None)
            ws = Path(td)
            (ws / ".local-agent").mkdir()
            (ws / ".local-agent" / "magent.profile.yaml").write_text("mcp:\n  enabled: false\n")
            apply_agent_profile(ws)
            self.assertFalse(config.MCP_ENABLED)


if __name__ == "__main__":
    unittest.main()
