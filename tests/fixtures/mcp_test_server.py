"""Minimal MCP stdio server for tests (tools/list + tools/call echo)."""

from __future__ import annotations

import json
import sys


def main() -> None:
    tools = [
        {
            "name": "echo",
            "description": "Echo arguments back",
            "inputSchema": {
                "type": "object",
                "properties": {"message": {"type": "string"}},
                "required": ["message"],
            },
        }
    ]
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        mid = msg.get("method")
        rid = msg.get("id")
        if mid == "initialize" and rid is not None:
            _reply(
                rid,
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "serverInfo": {"name": "magent-test", "version": "1"},
                },
            )
        elif mid == "tools/list" and rid is not None:
            _reply(rid, {"tools": tools})
        elif mid == "tools/call" and rid is not None:
            params = msg.get("params") or {}
            args = params.get("arguments") or {}
            _reply(
                rid,
                {
                    "content": [
                        {"type": "text", "text": json.dumps(args, ensure_ascii=False)}
                    ],
                    "isError": False,
                },
            )


def _reply(rid: int, result: dict) -> None:
    sys.stdout.write(
        json.dumps({"jsonrpc": "2.0", "id": rid, "result": result}, ensure_ascii=False)
        + "\n"
    )
    sys.stdout.flush()


if __name__ == "__main__":
    main()