from __future__ import annotations

import json
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from magent import config
from magent.config import PermissionMode
from magent.core import background_processes as bg
from magent.core.tool_registry import ToolContext, execute_tool, openai_tool_schemas
from magent.security.autonomous import autonomous_tool_decision
from magent.security.confirm import tool_needs_confirmation
from magent.tools.runtime_assertions import _playwright_missing

_SERVER = """
import http.server, sys
port = int(sys.argv[1])
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
s = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
print("Port 9 is in use, trying another one")
print("\\x1b[32m  Local:\\x1b[0m http://localhost:%d/" % port, flush=True)
s.serve_forever()
"""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _answers(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


class BackgroundProcessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.ws = Path(self.tmp.name)
        (self.ws / "serve.py").write_text(_SERVER, encoding="utf-8")
        (self.ws / "index.html").write_text(
            "<!doctype html><title>Shop</title><h1>Hello from the app</h1>", encoding="utf-8"
        )
        self.port = _free_port()
        call = "& " if sys.platform == "win32" else ""
        self.python = f"{call}'{sys.executable}'"
        self.command = f"{self.python} serve.py {self.port}"

    def tearDown(self) -> None:
        bg.stop(self.ws, "all")
        self.tmp.cleanup()

    def call(self, name: str, permission=PermissionMode.FULL, **args) -> dict:
        ctx = ToolContext(workspace=self.ws, permission=permission)
        return execute_tool(name, json.dumps(args), ctx)

    def serve(self, **args) -> dict:
        return self.call("run_terminal", command=self.command, background=True, **args)

    def test_start_read_stop(self) -> None:
        out = self.serve()
        self.assertEqual(out["url"], f"http://localhost:{self.port}/", out)
        self.assertEqual(out["status"], "running")
        self.assertIn("  Local: http://localhost", out["output"])
        again = self.serve()
        self.assertEqual(again["id"], out["id"])
        self.assertIn("already running", again["note"])
        self.assertEqual(again["output"], "")  # only new output is returned
        self.assertEqual(len(self.call("background_process", action="list")["processes"]), 1)
        self.assertTrue(self.call("background_process", action="stop", id=out["id"])["success"])
        # The server is a child of the shell: it must be gone too.
        time.sleep(0.3)
        self.assertFalse(_answers(self.port))
        self.assertFalse(self.call("background_process", action="read")["success"])

    def test_command_that_fails_is_reported_at_once(self) -> None:
        out = self.call("run_terminal", command=f"{self.python} missing.py", background="true")
        self.assertFalse(out["success"])
        self.assertIn("missing.py", out["output"])
        self.assertEqual(bg.listing(self.ws), [])

    def test_end_of_request_stops_all_but_kept_ones(self) -> None:
        self.serve()
        self.assertIn("Stopped", bg.end_of_request(self.ws)[0])
        self.assertFalse(_answers(self.port))
        self.serve(keep_running=True)
        self.assertIn(f"Still running at http://localhost:{self.port}/", bg.end_of_request(self.ws)[0])
        self.assertTrue(_answers(self.port))

    def test_cancel_stops_it(self) -> None:
        out = bg.start(self.ws, self.command, should_cancel=lambda: True)
        self.assertTrue(out["cancelled"])
        self.assertEqual(bg.listing(self.ws), [])

    def test_same_safety_checks_as_any_shell_command(self) -> None:
        denied = self.call("run_terminal", PermissionMode.EDIT, command="x", background=True)
        self.assertIn("FULL ACCESS", denied["error"])
        blocked = self.call("run_terminal", command="diskpart", background=True)
        self.assertIn("safety policy", blocked["error"])
        args = json.dumps({"command": "npm run dev", "background": True})
        with patch.object(config, "SHELL_CONFIRM_EVERY", True):
            needs, reason, _ = tool_needs_confirmation(
                "run_terminal", args, workspace=self.ws, permission=PermissionMode.FULL
            )
        self.assertTrue(needs)
        self.assertIn("keeps running in the background", reason)
        push = json.dumps({"command": "git push", "background": True})
        self.assertFalse(
            autonomous_tool_decision("run_terminal", push, workspace=self.ws, reason="").allow
        )

    def test_offered_only_with_shell_permission(self) -> None:
        (self.ws / "package.json").write_text(
            '{"scripts": {"dev": "next dev"}, "dependencies": {"next": "15"}}', encoding="utf-8"
        )
        (self.ws / "index.html").unlink()

        def names(permission) -> set[str]:
            schemas = openai_tool_schemas(workspace=self.ws, permission=permission)
            return {s["function"]["name"] for s in schemas}

        self.assertLessEqual({"background_process", "verify_runtime"}, names(PermissionMode.FULL))
        self.assertNotIn("background_process", names(PermissionMode.EDIT))

    def test_only_own_servers_can_be_opened(self) -> None:
        self.serve()
        self.assertEqual(
            bg.served_url(self.ws, f"http://127.0.0.1:{self.port}/a?b=1"),
            f"http://localhost:{self.port}/a?b=1",
        )
        for url in (
            f"http://localhost:{_free_port()}/",
            f"http://example.com:{self.port}/",
            f"http://localhost:{self.port}@example.com/",
            "http://localhost:bad/",
        ):
            self.assertIsNone(bg.served_url(self.ws, url), url)
        res = self.call("verify_runtime", page="http://localhost:1/", steps=[{"sleep_ms": 1}])
        self.assertFalse(res["success"])

    @unittest.skipIf(_playwright_missing(), "Playwright Chromium not installed")
    def test_browser_check_on_the_running_app(self) -> None:
        url = self.serve()["url"]
        res = self.call(
            "verify_runtime",
            page=url,
            steps=[{"wait_for": "h1"}, {"evaluate": "document.querySelector('h1').innerText"}],
        )
        self.assertTrue(res["passed"], res)
        self.assertEqual(res["values"][0]["value"], "Hello from the app")


if __name__ == "__main__":
    unittest.main()
