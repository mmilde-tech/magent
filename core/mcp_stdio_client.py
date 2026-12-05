# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Minimal MCP JSON-RPC client over stdio (no extra package required)."""

from __future__ import annotations

import json
import os
import subprocess
import threading
from typing import Any

_MAX_LINE = 4_000_000
_PROTOCOL = "2024-11-05"


class McpStdioClient:
    def __init__(
        self,
        *,
        command: str,
        args: list[str],
        env: dict[str, str] | None = None,
        cwd: str | None = None,
        timeout_sec: int = 60,
    ) -> None:
        self._timeout = timeout_sec
        self._lock = threading.Lock()
        self._next_id = 0
        merged = os.environ.copy()
        if env:
            merged.update(env)
        self._proc = subprocess.Popen(
            [command, *args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=cwd or None,
            env=merged,
        )
        if self._proc.stdin is None or self._proc.stdout is None:
            raise OSError("MCP process missing stdio pipes")
        self._initialized = False

    def close(self) -> None:
        proc = self._proc
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                except OSError:
                    pass

    def _send(self, payload: dict[str, Any]) -> None:
        line = json.dumps(payload, ensure_ascii=False)
        if len(line) > _MAX_LINE:
            raise ValueError("MCP message too large")
        assert self._proc.stdin is not None
        self._proc.stdin.write(line + "\n")
        self._proc.stdin.flush()

    def _read_response(self, req_id: int) -> dict[str, Any]:
        assert self._proc.stdout is not None
        while True:
            if self._proc.poll() is not None:
                err = (self._proc.stderr.read(8000) if self._proc.stderr else "") or ""
                raise RuntimeError(f"MCP server exited (code {self._proc.returncode}): {err[:500]}")
            line = self._proc.stdout.readline()
            if not line:
                raise RuntimeError("MCP server closed stdout")
            line = line.strip()
            if not line:
                continue
            if len(line) > _MAX_LINE:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if msg.get("id") == req_id:
                if "error" in msg:
                    err = msg["error"]
                    raise RuntimeError(
                        f"MCP error {err.get('code')}: {err.get('message', err)}"
                    )
                return msg.get("result") or {}

    def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            self._next_id += 1
            req_id = self._next_id
            self._send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "method": method,
                    "params": params or {},
                }
            )
            result = self._read_response(req_id)
            return result if isinstance(result, dict) else {}

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        with self._lock:
            self._send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def ensure_initialized(self) -> None:
        if self._initialized:
            return
        self.request(
            "initialize",
            {
                "protocolVersion": _PROTOCOL,
                "capabilities": {},
                "clientInfo": {"name": "magent", "version": "0.1"},
            },
        )
        self.notify("notifications/initialized")
        self._initialized = True

    def list_tools(self) -> list[dict[str, Any]]:
        self.ensure_initialized()
        result = self.request("tools/list")
        tools = result.get("tools") or []
        return [t for t in tools if isinstance(t, dict)]

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.ensure_initialized()
        return self.request(
            "tools/call",
            {"name": name, "arguments": arguments or {}},
        )