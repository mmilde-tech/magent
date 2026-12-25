# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Claude provider end to end through the real anthropic SDK against a local fake Messages API (SSE):
bootstrap → agent turn with one tool call → final answer."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from argparse import Namespace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from magent.core import user_config


def _sse(event: dict) -> bytes:
    return f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode()


class _FakeMessages(BaseHTTPRequestHandler):
    bodies: list[dict] = []

    def log_message(self, *_a) -> None:
        pass

    def do_GET(self) -> None:  # /v1/models
        body = json.dumps({"data": [{"id": "claude-opus-5-6", "type": "model", "display_name": "Claude Opus 5.6",
                                     "created_at": "2026-11-01T00:00:00Z"}],
                           "has_more": False, "first_id": "claude-opus-5-6", "last_id": "claude-opus-5-6"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        _FakeMessages.bodies.append(body)
        first = len(_FakeMessages.bodies) == 1
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        msg = {"id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": [],
               "stop_reason": None, "stop_sequence": None,
               "usage": {"input_tokens": 50, "output_tokens": 1, "cache_read_input_tokens": 0,
                         "cache_creation_input_tokens": 0}}
        events = [{"type": "message_start", "message": msg},
                  {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}]
        if first:
            events += [
                {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Reading."}},
                {"type": "content_block_stop", "index": 0},
                {"type": "content_block_start", "index": 1,
                 "content_block": {"type": "tool_use", "id": "toolu_01", "name": "read_file", "input": {}}},
                {"type": "content_block_delta", "index": 1,
                 "delta": {"type": "input_json_delta", "partial_json": '{"path": "README.md"}'}},
                {"type": "content_block_stop", "index": 1},
                {"type": "message_delta", "delta": {"stop_reason": "tool_use", "stop_sequence": None},
                 "usage": {"output_tokens": 20}},
            ]
        else:
            events += [
                {"type": "content_block_delta", "index": 0,
                 "delta": {"type": "text_delta", "text": "The README describes the demo project."}},
                {"type": "content_block_stop", "index": 0},
                {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                 "usage": {"output_tokens": 12}},
            ]
        events.append({"type": "message_stop"})
        for ev in events:
            self.wfile.write(_sse(ev))
        self.wfile.flush()


class ClaudeProviderE2E(unittest.TestCase):
    def setUp(self) -> None:
        _FakeMessages.bodies = []
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), _FakeMessages)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        self._td.cleanup()

    def test_agent_turn_with_tool_call(self) -> None:
        from magent import providers
        from magent.core.startup import bootstrap
        from tests.harness.capture_ui import CaptureUI

        cfg = self.root / "config.toml"
        url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        user_config.save_data(cfg, {"default": {"provider": "claude"},
                                    "providers": {"claude": {"kind": "anthropic", "base_url": url}}})
        ws = self.root / "ws"
        ws.mkdir()
        (ws / "README.md").write_text("# demo\nA small demo project.\n", encoding="utf-8")
        args = Namespace(workspace=ws, model=None, read_only=False, resume=None, no_analyze=True, analyze=False)
        with patch.dict(os.environ, {"MAGENT_CONFIG_FILE": str(cfg), "ANTHROPIC_API_KEY": "sk-ant-test"}), patch(
            "magent.config.AGENT_STATE_DIR", self.root / "state"
        ):
            os.environ.pop("MAGENT_PROVIDER", None)
            _s, _m, _w, _p, _o, err = bootstrap(args)
            self.assertIn("magent provider use claude", err or "")  # cloud: consent first
            providers.record_consent(providers.active_provider())
            session, model_id, *_rest, err = bootstrap(args)
            self.assertIsNone(err)
            self.assertEqual(model_id, "claude-opus-5-6")
            assert session is not None
            ui = CaptureUI()
            session.run_turn("What does README.md say? Read it first.", ui)

        self.assertGreaterEqual(len(_FakeMessages.bodies), 2, "\n".join(ui.lines[-20:]))
        self.assertTrue(any(t["name"] == "read_file" and t["result"].get("success") for t in ui.tool_log),
                        ui.tool_log)
        first, second = _FakeMessages.bodies[0], _FakeMessages.bodies[1]
        for body in (first, second):
            for banned in ("temperature", "top_p", "top_k", "fallbacks"):  # custom URL: no fallback beta
                self.assertNotIn(banned, body)
            self.assertEqual(body["thinking"]["type"], "adaptive")
            self.assertIn(body["output_config"]["effort"], ("medium", "high"))
            self.assertIsInstance(body["system"], str)
        self.assertTrue(all(t.get("eager_input_streaming") for t in first["tools"]))
        last_user = second["messages"][-1]
        self.assertEqual(last_user["role"], "user")
        self.assertEqual(last_user["content"][0]["type"], "tool_result")
        self.assertEqual(last_user["content"][0]["tool_use_id"], "toolu_01")
        self.assertIn("demo", json.dumps(last_user["content"][0]["content"]))
        self.assertTrue(any("README describes" in ln for ln in ui.lines), ui.lines[-10:])


if __name__ == "__main__":
    unittest.main()
