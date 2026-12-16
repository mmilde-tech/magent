# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""MCP JSON-RPC clients: stdio, streamable HTTP, and legacy HTTP+SSE.

Responses arrive on reader threads and are matched to waiting requests by id, so every
request has a real timeout and can be cancelled while the server is still working.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urljoin, urlsplit

import httpx

from core.mcp_config import McpServerConfig, expand_vars

PROTOCOL_VERSION = "2025-06-18"
_MAX_MESSAGE = 16_000_000
_MAX_TOOL_PAGES = 50
_STDERR_LINES = 40
# Secrets of mAgent itself that a server process has no business seeing.
_PRIVATE_ENV = ("MAGENT_DESKTOP_BRIDGE_TOKEN",)


class McpError(RuntimeError):
    """Protocol, transport, or server error."""


class McpCancelled(McpError):
    """The user stopped the turn while a request was running."""


class McpClosed(McpError):
    """The connection is gone; a new client is needed."""


class McpHttpError(McpError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class McpAuthRequired(McpError):
    """HTTP 401 — carries the WWW-Authenticate challenge for OAuth discovery."""

    def __init__(self, challenge: str = "") -> None:
        super().__init__("Sign-in required")
        self.challenge = challenge


class TokenSource(Protocol):
    def access_token(self) -> str | None: ...

    def refresh(self, rejected: str | None) -> bool: ...


class _Pending:
    def __init__(self) -> None:
        self.done = threading.Event()
        self.result: dict[str, Any] = {}
        self.error: Exception | None = None


class McpClient:
    """Shared request bookkeeping; subclasses deliver messages with ``_send``."""

    def __init__(self, *, workspace: Path, timeout_sec: int = 60) -> None:
        self.workspace = workspace
        self.timeout_sec = timeout_sec
        self.server_info: dict[str, Any] = {}
        self.tools_changed = False
        self.protocol_version: str | None = None
        self._pending: dict[Any, _Pending] = {}
        self._next_id = 0
        self._state_lock = threading.Lock()
        self._closed_reason: Exception | None = None

    # -- transport hooks --
    def _send(self, msg: dict[str, Any]) -> None:
        raise NotImplementedError

    def close(self) -> None:
        self._mark_closed(McpClosed("Connection closed"))

    @property
    def alive(self) -> bool:
        return self._closed_reason is None

    # -- requests --
    def request(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        timeout: float | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        slot = _Pending()
        with self._state_lock:
            if self._closed_reason:
                raise self._closed_reason
            self._next_id += 1
            req_id = self._next_id
            self._pending[req_id] = slot
        limit = timeout or self.timeout_sec
        deadline = time.monotonic() + limit
        try:
            self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}})
            while not slot.done.wait(0.1):
                if should_cancel and should_cancel():
                    self._abandon(req_id, "cancelled by user")
                    raise McpCancelled("MCP call cancelled.")
                if time.monotonic() >= deadline:
                    self._abandon(req_id, "timeout")
                    raise McpError(f"No response to {method} within {limit:g}s")
        finally:
            with self._state_lock:
                self._pending.pop(req_id, None)
        if slot.error:
            raise slot.error
        return slot.result

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def _abandon(self, req_id: int, reason: str) -> None:
        try:
            self.notify("notifications/cancelled", {"requestId": req_id, "reason": reason})
        except (McpError, OSError, ValueError):
            pass

    def _waiting(self, req_id: Any) -> _Pending | None:
        """The request still waiting for an answer, if any."""
        with self._state_lock:
            slot = self._pending.get(req_id)
        return slot if slot and not slot.done.is_set() else None

    def _fail(self, req_id: Any, exc: Exception) -> None:
        slot = self._waiting(req_id)
        if slot:
            slot.error = exc
            slot.done.set()

    def _mark_closed(self, exc: Exception) -> None:
        with self._state_lock:
            if self._closed_reason is None:
                self._closed_reason = exc
            waiting = list(self._pending)
        for req_id in waiting:
            self._fail(req_id, exc)

    def _dispatch(self, msg: Any) -> None:
        """Handle one incoming message: response, server request, or notification."""
        if isinstance(msg, list):
            for item in msg:
                self._dispatch(item)
            return
        if not isinstance(msg, dict):
            return
        method = msg.get("method")
        req_id = msg.get("id")
        if method is None:
            slot = self._waiting(req_id)
            if slot is None:
                return
            err = msg.get("error")
            if err is not None:
                detail = err.get("message", err) if isinstance(err, dict) else err
                code = err.get("code") if isinstance(err, dict) else None
                slot.error = McpError(f"MCP error {code}: {detail}")
            else:
                result = msg.get("result")
                slot.result = result if isinstance(result, dict) else {}
            slot.done.set()
            return
        if req_id is None:
            if method == "notifications/tools/list_changed":
                self.tools_changed = True
            return
        reply: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id}
        if method == "ping":
            reply["result"] = {}
        elif method == "roots/list":
            reply["result"] = {
                "roots": [{"uri": self.workspace.resolve().as_uri(), "name": self.workspace.name}]
            }
        else:
            reply["error"] = {"code": -32601, "message": f"Not supported by mAgent: {method}"}
        try:
            self._send(reply)
        except (McpError, OSError, ValueError):
            pass

    # -- MCP methods --
    def initialize(self, *, timeout: float | None = None) -> None:
        result = self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"roots": {}},
                "clientInfo": {"name": "mAgent", "version": "1.0"},
            },
            timeout=timeout,
        )
        self.protocol_version = str(result.get("protocolVersion") or PROTOCOL_VERSION)
        info = result.get("serverInfo")
        self.server_info = info if isinstance(info, dict) else {}
        self.notify("notifications/initialized")

    def list_tools(self) -> list[dict[str, Any]]:
        self.tools_changed = False
        tools: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(_MAX_TOOL_PAGES):
            page = self.request("tools/list", {"cursor": cursor} if cursor else {})
            tools += [t for t in page.get("tools") or [] if isinstance(t, dict)]
            cursor = page.get("nextCursor")
            if not cursor:
                break
        return tools

    def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        should_cancel: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        return self.request(
            "tools/call", {"name": name, "arguments": arguments or {}}, should_cancel=should_cancel
        )


# --- stdio -------------------------------------------------------------------


def _launch_command(command: str, args: list[str], env: dict[str, str]) -> list[str] | str:
    """Resolve npx/uvx style shims; Windows batch files need cmd.exe with every word quoted."""
    path = env.get("PATH") or env.get("Path")
    resolved = shutil.which(command, path=path)
    if not resolved:
        raise McpError(f"Command not found: {command} — is it installed and on PATH?")
    if sys.platform == "win32" and resolved.lower().endswith((".cmd", ".bat")):
        words = " ".join('"' + w.replace('"', '""') + '"' for w in [resolved, *args])
        return f'"{os.environ.get("COMSPEC", "cmd.exe")}" /d /s /c "{words}"'
    return [resolved, *args]


class McpStdioClient(McpClient):
    def __init__(
        self,
        *,
        command: str,
        args: list[str],
        env: dict[str, str] | None = None,
        cwd: str | None = None,
        workspace: Path,
        timeout_sec: int = 60,
    ) -> None:
        super().__init__(workspace=workspace, timeout_sec=timeout_sec)
        merged = {k: v for k, v in os.environ.items() if k not in _PRIVATE_ENV}
        merged.update(env or {})
        extra: dict[str, Any] = (
            {"creationflags": subprocess.CREATE_NO_WINDOW}
            if sys.platform == "win32"
            else {"start_new_session": True}
        )
        self._write_lock = threading.Lock()
        self._stderr: deque[str] = deque(maxlen=_STDERR_LINES)
        try:
            self._proc = subprocess.Popen(
                _launch_command(command, args, merged),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=cwd or str(workspace),
                env=merged,
                **extra,
            )
        except OSError as exc:
            raise McpError(f"Could not start {command}: {exc}") from exc
        # stderr must be drained or a chatty server blocks on a full pipe.
        self._err_thread = threading.Thread(
            target=self._read_stderr, name="mcp-stderr", daemon=True
        )
        self._err_thread.start()
        self._out_thread = threading.Thread(
            target=self._read_stdout, name="mcp-stdout", daemon=True
        )
        self._out_thread.start()

    def _read_stderr(self) -> None:
        assert self._proc.stderr is not None
        with self._proc.stderr as stream:
            for line in stream:
                if line.strip():
                    self._stderr.append(line.rstrip()[:500])

    def _read_stdout(self) -> None:
        assert self._proc.stdout is not None
        with self._proc.stdout as stream:
            for line in stream:
                if len(line) > _MAX_MESSAGE:
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue  # servers sometimes print banners to stdout
                self._dispatch(msg)
        try:
            code: int | None = self._proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            code = None
        self._err_thread.join(timeout=1)
        tail = " | ".join(list(self._stderr)[-6:])
        self._mark_closed(
            McpClosed(f"Server process exited (code {code})" + (f": {tail[:800]}" if tail else ""))
        )

    def _send(self, msg: dict[str, Any]) -> None:
        assert self._proc.stdin is not None
        try:
            with self._write_lock:
                self._proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
                self._proc.stdin.flush()
        except (OSError, ValueError) as exc:
            # The stdout reader knows the exit code and stderr; let it report first.
            if threading.current_thread() is not self._out_thread:
                self._out_thread.join(timeout=3)
            raise self._closed_reason or McpClosed(f"Server stopped reading: {exc}") from exc

    def close(self) -> None:
        super().close()
        proc = self._proc
        try:
            if proc.stdin:
                proc.stdin.close()  # the polite MCP shutdown signal
        except (OSError, ValueError):
            pass
        try:
            proc.wait(timeout=1.5)
            return
        except subprocess.TimeoutExpired:
            pass
        # npx/uvx start the real server as a child: stop the whole tree.
        try:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                    capture_output=True,
                    timeout=10,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            else:
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()


# --- HTTP --------------------------------------------------------------------


def _origin(url: str) -> tuple[str, str, int | None]:
    p = urlsplit(url)
    return p.scheme, p.hostname or "", p.port or {"http": 80, "https": 443}.get(p.scheme)


def _iter_sse(lines: Iterable[str]) -> Iterator[tuple[str, str]]:
    """Yield (event, data) pairs from a text/event-stream body."""
    event, data = "message", []
    for line in lines:
        if not line:
            if data:
                yield event, "\n".join(data)
            event, data = "message", []
            continue
        key, _, value = line.partition(":")  # comment lines have an empty key
        value = value.removeprefix(" ")
        if key == "event":
            event = value
        elif key == "data":
            data.append(value)


class _HttpBase(McpClient):
    def __init__(
        self,
        *,
        url: str,
        headers: dict[str, str] | None = None,
        tokens: TokenSource | None = None,
        workspace: Path,
        timeout_sec: int = 60,
    ) -> None:
        super().__init__(workspace=workspace, timeout_sec=timeout_sec)
        self.url = url
        self._headers = dict(headers or {})
        self._tokens = tokens
        self._http = httpx.Client(
            timeout=httpx.Timeout(timeout_sec, connect=15.0), follow_redirects=False
        )

    def _request_headers(self) -> tuple[dict[str, str], str | None]:
        headers = {"Accept": "application/json, text/event-stream", **self._headers}
        token = self._tokens.access_token() if self._tokens else None
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if self.protocol_version:
            headers["MCP-Protocol-Version"] = self.protocol_version
        return headers, token

    def _open(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        """Send one streaming request: token refresh, same-origin redirects, HTTP errors."""
        refreshed = False
        for _ in range(5):
            headers, token = self._request_headers()
            resp = self._http.send(
                self._http.build_request(method, url, headers=headers, **kwargs), stream=True
            )
            if resp.status_code in (307, 308):
                target = urljoin(url, resp.headers.get("location", ""))
                resp.close()
                # Configured headers can hold API keys: never forward them to another host.
                if _origin(target) != _origin(url):
                    raise McpError(f"Server redirects to another host ({target}) — use that URL")
                url = target
                continue
            if resp.status_code == 401:
                challenge = resp.headers.get("www-authenticate", "")
                resp.close()
                if self._tokens and token and not refreshed and self._tokens.refresh(token):
                    refreshed = True
                    continue
                raise McpAuthRequired(challenge)
            if resp.status_code >= 300:
                try:
                    body = resp.read().decode("utf-8", "replace").strip()
                finally:
                    resp.close()
                raise McpHttpError(
                    resp.status_code, f"HTTP {resp.status_code} from server: {body[:300]}"
                )
            return resp
        raise McpError("Too many redirects")

    def close(self) -> None:
        super().close()
        self._http.close()


class McpHttpClient(_HttpBase):
    """Streamable HTTP: each message is a POST answered with JSON or an SSE stream."""

    _session_id: str | None = None

    def _request_headers(self) -> tuple[dict[str, str], str | None]:
        headers, token = super()._request_headers()
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers, token

    def _send(self, msg: dict[str, Any]) -> None:
        if "id" in msg and "method" in msg:
            threading.Thread(
                target=self._exchange, args=(msg,), name="mcp-http", daemon=True
            ).start()
            return
        try:
            self._open("POST", self.url, json=msg).close()
        except httpx.HTTPError as exc:
            raise McpError(f"Connection failed: {exc}") from exc

    def _exchange(self, msg: dict[str, Any]) -> None:
        req_id = msg["id"]
        try:
            resp = self._open("POST", self.url, json=msg)
            try:
                self._session_id = resp.headers.get("mcp-session-id") or self._session_id
                if "text/event-stream" in resp.headers.get("content-type", ""):
                    for _event, data in _iter_sse(resp.iter_lines()):
                        self._dispatch(json.loads(data))
                        if self._waiting(req_id) is None:
                            return
                else:
                    self._dispatch(json.loads(resp.read()))
            finally:
                resp.close()
            self._fail(req_id, McpError("Server sent no response"))
        except McpHttpError as exc:
            if exc.status == 404 and self._session_id:
                self._mark_closed(McpClosed("Server session expired"))
            else:
                self._fail(req_id, exc)
        except httpx.HTTPError as exc:
            self._fail(req_id, McpError(f"Connection failed: {exc or type(exc).__name__}"))
        except ValueError as exc:
            self._fail(req_id, McpError(f"Server did not answer with MCP JSON: {exc}"))
        except Exception as exc:  # a waiting request must always be released
            self._fail(req_id, exc)

    def close(self) -> None:
        if self._session_id and self.alive:
            try:
                self._http.delete(self.url, headers=self._request_headers()[0], timeout=3)
            except httpx.HTTPError:
                pass
        super().close()


class McpSseClient(_HttpBase):
    """Legacy HTTP+SSE: one GET stream carries all replies; messages go to its endpoint."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._endpoint: str | None = None
        self._ready = threading.Event()
        threading.Thread(target=self._read_stream, name="mcp-sse", daemon=True).start()
        if not self._ready.wait(20):
            self.close()
            raise McpError("SSE server did not announce its endpoint")
        if self._closed_reason:
            self._http.close()
            raise self._closed_reason

    def _read_stream(self) -> None:
        reason: Exception = McpClosed("SSE stream ended")
        try:
            resp = self._open("GET", self.url, timeout=httpx.Timeout(15.0, read=None))
            try:
                for event, data in _iter_sse(resp.iter_lines()):
                    if event == "endpoint":
                        endpoint = urljoin(self.url, data.strip())
                        if _origin(endpoint) != _origin(self.url):
                            raise McpError("SSE endpoint points to another host")
                        self._endpoint = endpoint
                        self._ready.set()
                    elif event == "message":
                        self._dispatch(json.loads(data))
            finally:
                resp.close()
        except McpError as exc:
            reason = exc
        except Exception as exc:  # httpx errors, bad JSON, or close() under the reader
            reason = McpClosed(f"SSE connection failed: {exc}")
        self._mark_closed(reason)
        self._ready.set()

    def _send(self, msg: dict[str, Any]) -> None:
        if not self._endpoint:
            raise self._closed_reason or McpClosed("SSE stream not open")
        try:
            self._open("POST", self._endpoint, json=msg).close()
        except httpx.HTTPError as exc:
            raise McpError(f"Connection failed: {exc}") from exc


# --- Factory -----------------------------------------------------------------


def connect(
    srv: McpServerConfig,
    workspace: Path,
    *,
    tokens: TokenSource | None = None,
    startup_timeout: float = 60,
) -> McpClient:
    """Start or reach the server and complete the MCP handshake."""

    def ex(value: str) -> str:
        return expand_vars(value, workspace)

    if not srv.is_remote:
        client = McpStdioClient(
            command=ex(srv.command),
            args=[ex(a) for a in srv.args],
            env={k: ex(v) for k, v in srv.env.items()},
            cwd=str(workspace / ex(srv.cwd)) if srv.cwd else None,
            workspace=workspace,
            timeout_sec=srv.timeout_sec,
        )
        return _handshake(client, startup_timeout)
    common: dict[str, Any] = {
        "url": ex(srv.url),
        "headers": {k: ex(v) for k, v in srv.headers.items()},
        "tokens": tokens,
        "workspace": workspace,
        "timeout_sec": srv.timeout_sec,
    }
    if srv.transport == "sse":
        return _handshake(McpSseClient(**common), startup_timeout)
    try:
        return _handshake(McpHttpClient(**common), startup_timeout)
    except McpHttpError as exc:
        if srv.transport == "auto" and exc.status in (400, 404, 405):
            try:
                return _handshake(McpSseClient(**common), startup_timeout)
            except McpAuthRequired:
                raise
            except McpError:
                pass  # the first error describes the configured URL better
        raise


def _handshake(client: McpClient, timeout: float) -> McpClient:
    try:
        client.initialize(timeout=timeout)
    except BaseException:
        client.close()
        raise
    return client
