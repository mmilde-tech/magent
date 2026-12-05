# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde@gmail.com)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Describe images with a VLM while the main agent uses a text-only coding model."""

from __future__ import annotations

from pathlib import Path

from openai import OpenAI

import config
from config import LLM_TIMEOUT_SEC, LM_STUDIO_API_KEY
from core import lmstudio
from core.llm_chat import complete_chat
from core.text_sanitize import strip_think_blocks
from core.vision import build_user_content, downscale_images_for_vision, model_supports_vision

_DESCRIBE_INSTRUCTION = """You describe screenshot(s) for a **coding assistant that cannot see images**.
Be factual and concise: layout, visible text, colors, contrast, UI controls, errors on screen.
If the user named a task below, focus on what matters for that task."""


def vision_bridge_configured() -> bool:
    return bool(config.VISION_MODEL_ID.strip()) or config.VISION_LLAMA_ENABLED


def resolve_vision_model_id(main_model_id: str) -> str | None:
    """Model id for screenshot QA / image describe — may differ from the coding model."""
    explicit = config.VISION_MODEL_ID.strip()
    if explicit:
        return explicit
    meta = lmstudio.llm_detail(main_model_id)
    if model_supports_vision(
        main_model_id,
        kind=meta.kind if meta else None,
        capabilities=list(meta.capabilities) if meta else None,
    ):
        return main_model_id
    return None


def create_vision_client() -> OpenAI:
    return OpenAI(
        base_url=config.VISION_LM_BASE_URL,
        api_key=LM_STUDIO_API_KEY,
        timeout=LLM_TIMEOUT_SEC,
        max_retries=0,
    )


def apply_vision_bridge_for_text_model(
    user_text: str,
    image_paths: list[Path],
) -> tuple[str, list[Path], str | None, str | None]:
    """
    When the coding model is text-only, describe attachments via VLM and clear image_paths.
    Returns (user_text, image_paths, status_message, error_message).
    """
    if not image_paths:
        return user_text, image_paths, None, None
    if not vision_bridge_configured():
        names = ", ".join(p.name for p in image_paths)
        return (
            user_text + f"\n\n[Attached images not sent — vision unsupported: {names}]",
            [],
            None,
            "Set MAGENT_VISION_LLAMA_MODEL (E:\\models\\…VLM.gguf + mmproj) or "
            "MAGENT_VISION_MODEL_ID + MAGENT_VISION_LM_HOST; restart mAgent after setx.",
        )
    augmented, v_err = describe_user_images(image_paths, user_text)
    if v_err:
        names = ", ".join(p.name for p in image_paths)
        return (
            user_text + f"\n\n[Attached images not sent — vision bridge failed: {names}]",
            [],
            None,
            v_err,
        )
    return augmented, [], "Attached images summarized as text for the coding model.", None


def describe_user_images(
    image_paths: list[Path],
    user_text: str,
    *,
    vision_model_id: str | None = None,
) -> tuple[str, str | None]:
    """
    Run a vision model once; return user_text augmented with a text description.
    On failure returns (original user_text, error message).
    """
    if not image_paths:
        return user_text, None
    model_id = (vision_model_id or "").strip() or config.VISION_MODEL_ID.strip()
    if not model_id:
        return user_text, "MAGENT_VISION_MODEL_ID is not set"

    if config.VISION_LM_HOST:
        meta = None
    else:
        meta = lmstudio.llm_detail(model_id)
    if meta is not None and not model_supports_vision(
        model_id,
        kind=meta.kind if meta else None,
        capabilities=list(meta.capabilities) if meta else None,
    ):
        return (
            user_text,
            f"Model {model_id} does not look like a vision model — pick a VLM id for MAGENT_VISION_MODEL_ID",
        )

    paths = downscale_images_for_vision(
        image_paths, max_edge=config.VISION_DESCRIBE_MAX_EDGE
    )
    prompt = f"{_DESCRIBE_INSTRUCTION}\n\nUser message:\n{user_text.strip()}"
    content = build_user_content(prompt, paths)
    client = create_vision_client()
    message, err, _progress = complete_chat(
        client,
        model=model_id,
        messages=[{"role": "user", "content": content}],
        tools=None,
        stream=False,
    )
    if err or message is None:
        return user_text, err or "vision describe call failed"
    body = strip_think_blocks(message.content or "").strip()
    if not body:
        return user_text, "vision model returned empty description"
    cap = config.VISION_SUMMARY_MAX_CHARS
    if cap > 0 and len(body) > cap:
        body = body[: cap - 24] + f"\n…[{len(body) - cap + 24} chars trimmed]"
    names = ", ".join(p.name for p in image_paths)
    augmented = (
        f"{user_text.rstrip()}\n\n"
        f"---\n"
        f"[Vision summary of attached image(s): {names}]\n"
        f"{body}\n"
        f"---\n"
        f"Use the summary above as ground truth for pixels; the coding model did not receive raw images."
    )
    return augmented, None