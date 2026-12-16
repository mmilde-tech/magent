"""In-process MCP HTTP server for tests: streamable HTTP, legacy SSE, optional OAuth."""

from __future__ import annotations

import json
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

TOOLS = [
    {
        "name": "find",
        "description": "Find items",
        "inputSchema": {
            "type": "object",
            "properties": {"q": {"type": "string", "description": "Search words"}},
        },
        "annotations": {"readOnlyHint": True},
    },
    {"name": "Create Item", "inputSchema": {"type": "object"}},
]


class FakeMcpServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, *, oauth: bool = False, legacy_sse: bool = False) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.oauth = oauth
        self.legacy_sse = legacy_sse
        self.base = f"http://127.0.0.1:{self.server_address[1]}"
        self.valid_token = "token-1"
        self.session = "s1"
        self.seen: list[tuple[str, dict]] = []
        self.calls: list[dict] = []
        self.token_forms: list[dict] = []
        self.sse: queue.Queue = queue.Queue()
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.sse.put(None)
        self.shutdown()
        self.server_close()


class _Handler(BaseHTTPRequestHandler):
    server: FakeMcpServer

    def log_message(self, format, *args) -> None:
        pass

    def _send(self, code: int, body: object = None, ctype="application/json", **headers) -> None:
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        srv, path = self.server, urlsplit(self.path).path
        if srv.oauth and path == "/.well-known/oauth-protected-resource/mcp":
            self._send(200, {"resource": f"{srv.base}/mcp", "authorization_servers": [srv.base]})
        elif srv.oauth and path == "/.well-known/oauth-authorization-server":
            self._send(
                200,
                {
                    "issuer": srv.base,
                    "authorization_endpoint": f"{srv.base}/authorize",
                    "token_endpoint": f"{srv.base}/token",
                    "registration_endpoint": f"{srv.base}/register",
                },
            )
        elif srv.legacy_sse and path == "/mcp":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(b"event: endpoint\ndata: /messages\n\n")
            while (msg := srv.sse.get()) is not None:
                self.wfile.write(f"event: message\ndata: {json.dumps(msg)}\n\n".encode())
        else:
            self._send(404, {})

    def do_DELETE(self) -> None:
        self._send(200, {})

    def do_POST(self) -> None:
        srv, path = self.server, urlsplit(self.path).path
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        if path == "/register":
            return self._send(201, {"client_id": "c1", "token_endpoint_auth_method": "none"})
        if path == "/token":
            srv.token_forms.append({k: v[0] for k, v in parse_qs(raw).items()})
            return self._send(
                200,
                {"access_token": srv.valid_token, "refresh_token": "r1", "expires_in": 3600},
            )
        if path == "/moved":
            return self._send(307, {}, Location="/mcp")
        if path == "/elsewhere":
            return self._send(307, {}, Location="http://localhost:1/mcp")
        if srv.legacy_sse and path == "/mcp":
            return self._send(405, {})
        if srv.oauth and self.headers.get("Authorization") != f"Bearer {srv.valid_token}":
            meta = f"{srv.base}/.well-known/oauth-protected-resource/mcp"
            return self._send(
                401, {}, WWW_Authenticate=f'Bearer resource_metadata="{meta}", scope="items"'
            )
        msg = json.loads(raw)
        method = msg.get("method")
        srv.seen.append((method, dict(self.headers)))
        sid = self.headers.get("Mcp-Session-Id")
        if not srv.legacy_sse and method != "initialize" and sid != srv.session:
            return self._send(404, {})
        if "id" not in msg:
            return self._send(202, {})
        if method == "initialize":
            result: dict = {"protocolVersion": "2025-06-18", "serverInfo": {"name": "fake"}}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        else:
            srv.calls.append(msg["params"])
            result = {"content": [{"type": "text", "text": json.dumps(msg["params"])}]}
        reply = {"jsonrpc": "2.0", "id": msg["id"], "result": result}
        if srv.legacy_sse:
            srv.sse.put(reply)
            return self._send(202, {})
        if method == "tools/call":  # answer through a stream, after an unrelated notification
            note = {"jsonrpc": "2.0", "method": "notifications/message", "params": {}}
            body = "".join(f"data: {json.dumps(m)}\n\n" for m in (note, reply))
            return self._send(200, body, ctype="text/event-stream")
        self._send(200, reply, Mcp_Session_Id=srv.session)
