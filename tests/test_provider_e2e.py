# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""A configured (non-implicit) provider end to end: bootstrap → one agent turn against a local fake
OpenAI-compatible server. No llama.cpp fields may reach a non-llama server."""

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

_LLAMA_FIELDS = ("top_k", "repeat_penalty", "cache_prompt", "chat_template_kwargs", "return_progress")


class _Fake(BaseHTTPRequestHandler):
    requests: list[dict] = []

    def log_message(self, *_a) -> None:
        pass

    def _json(self, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        self._json({"object": "list", "data": [{"id": "served-model", "object": "model"}]})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        _Fake.requests.append({"body": body, "auth": self.headers.get("Authorization", "")})
        if body.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for delta, fr in (({"role": "assistant", "content": "A README explains the project."}, None), ({}, "stop")):
                chunk = {"id": "c", "object": "chat.completion.chunk", "created": 0, "model": body.get("model"),
                         "choices": [{"index": 0, "delta": delta, "finish_reason": fr}]}
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")
            return
        msg = {"role": "assistant", "content": "A README explains the project."}
        self._json({"id": "c", "object": "chat.completion", "created": 0, "model": body.get("model"),
                    "choices": [{"index": 0, "message": msg, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10}})


class ConfiguredProviderE2E(unittest.TestCase):
    def setUp(self) -> None:
        _Fake.requests = []
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), _Fake)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self._td = tempfile.TemporaryDirectory()
        self.root = Path(self._td.name)

    def tearDown(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()
        self._td.cleanup()

    def test_turn_on_openai_compatible_provider(self) -> None:
        from magent.core.startup import bootstrap
        from tests.harness.capture_ui import CaptureUI

        cfg = self.root / "config.toml"
        url = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"
        user_config.save_data(
            cfg,
            {
                "default": {"provider": "lan"},
                "providers": {"lan": {"kind": "openai-compatible", "base_url": url, "api_key_env": "LAN_KEY"}},
            },
        )
        ws = self.root / "ws"
        ws.mkdir()
        (ws / "README.md").write_text("# demo\n", encoding="utf-8")
        args = Namespace(workspace=ws, model=None, read_only=False, resume=None, no_analyze=True, analyze=False)
        with patch.dict(os.environ, {"MAGENT_CONFIG_FILE": str(cfg), "LAN_KEY": "lan-secret"}), patch(
            "magent.core.startup.llama_server.ensure_all_running"
        ) as start_llama:
            os.environ.pop("MAGENT_PROVIDER", None)
            session, model_id, _ws, _perm, online, err = bootstrap(args)
            self.assertIsNone(err)
            self.assertTrue(online)
            self.assertEqual(model_id, "served-model")  # local server: its only model is picked
            start_llama.assert_not_called()  # no llama-server for another provider
            assert session is not None
            session.run_turn("What is the README file for? Answer in one sentence.", CaptureUI())

        self.assertTrue(_Fake.requests, "the provider never received a request")
        for req in _Fake.requests:
            self.assertEqual(req["body"].get("model"), "served-model")
            self.assertEqual(req["auth"], "Bearer lan-secret")
            extra = set(req["body"]) & set(_LLAMA_FIELDS)
            self.assertFalse(extra, f"llama.cpp fields sent to a non-llama server: {extra}")


if __name__ == "__main__":
    unittest.main()
