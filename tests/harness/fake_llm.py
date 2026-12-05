# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

from core.llm_stream_stats import StreamProgress


def make_tool_call(
    name: str,
    arguments: dict[str, Any],
    *,
    call_id: str = "call_harness_1",
) -> SimpleNamespace:
    return SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(name=name, arguments=json.dumps(arguments)),
    )


def make_chat_completion(
    content: str = "",
    tool_calls: list[SimpleNamespace] | None = None,
) -> tuple[SimpleNamespace, None, StreamProgress]:
    message = SimpleNamespace(content=content, tool_calls=tool_calls or [])
    return message, None, StreamProgress()