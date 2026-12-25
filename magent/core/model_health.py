# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

from magent import config as _config
from magent.core.vision import model_supports_vision


def doctor_model_lines(model_id: str) -> list[str]:
    """Heuristic warnings for /doctor — not a hard gate."""
    low = model_id.lower()
    lines: list[str] = []
    good = any(
        tag in low
        for tag in (
            "coder",
            "codestral",
            "deepseek-coder",
            "starcoder",
            "qwen2.5-coder",
            "qwen3-coder",
        )
    )
    if not good:
        if any(tag in low for tag in ("uncensored", "abliterated", "dolphin", "mytho")):
            lines.append(
                "Model looks like general chat, not a coder — weak tool_calling expected. "
                "Prefer Qwen2.5-Coder (or similar) for Agent mode."
            )
        elif "instruct" in low and "coder" not in low:
            lines.append(
                f"Instruct model — verify tool calling on {_config.MODEL_SERVER_NAME}. "
                "Coder-tuned models work better with mAgent."
            )
    if model_supports_vision(model_id):
        lines.append("Vision-capable id — OK for /attach; smoke vision QA only for true VLMs.")
    return lines