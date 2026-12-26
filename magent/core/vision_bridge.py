# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde@gmail.com)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Describe images with a VLM while the main agent uses a text-only coding model."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from openai import OpenAI

from magent import config
from magent.config import LLM_TIMEOUT_SEC, LM_STUDIO_API_KEY
from magent.core import lmstudio
from magent.core.llm_chat import complete_chat
from magent.core.text_sanitize import strip_think_blocks
from magent.core.vision import build_user_content, downscale_images_for_vision, model_supports_vision

_DESCRIBE_INSTRUCTION = """You describe screenshot(s) for a **coding assistant that cannot see images**.
Be factual and concise: layout, visible text, colors, contrast, UI controls, errors on screen.
If the user named a task below, focus on what matters for that task."""


def _vision_role():
    """(provider, model) of a usable ``[roles] vision`` entry in config.toml, else None."""
    try:
        from magent.providers.roles import role_provider

        return role_provider("vision")
    except Exception:
        return None


def vision_bridge_configured() -> bool:
    return (
        bool(config.VISION_MODEL_ID.strip())
        or config.VISION_LLAMA_ENABLED
        or _vision_role() is not None
    )


def resolve_vision_model_id(main_model_id: str) -> str | None:
    """Model id for screenshot QA / image describe — may differ from the coding model."""
    role = _vision_role()
    if role is not None:
        return role[1]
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
    if _vision_role() is not None:
        from magent.providers.roles import role_client

        return role_client("vision", None, "")[0]
    return OpenAI(
        base_url=config.VISION_LM_BASE_URL,
        api_key=LM_STUDIO_API_KEY,
        timeout=LLM_TIMEOUT_SEC,
        max_retries=0,
    )


def apply_vision_bridge_for_text_model(
    user_text: str,
    image_paths: list[Path],
    *,
    on_status: Callable[[str], None] | None = None,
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
    from magent.core.intent_signals import user_visual_recreate_intent

    recreate = user_visual_recreate_intent(user_text)
    from magent.core.llama_server import vision_server

    # The vision model is in memory only while it looks at these images.
    with vision_server(on_status) as start_err:
        if start_err:
            augmented, v_err = user_text, start_err
        else:
            augmented, v_err = describe_user_images(image_paths, user_text)
    if v_err:
        names = ", ".join(p.name for p in image_paths)
        return (
            user_text + f"\n\n[Attached images not sent — vision bridge failed: {names}]",
            [],
            None,
            v_err,
        )
    status = (
        "Attached images converted to a design spec for the coding model."
        if recreate
        else "Attached images summarized as text for the coding model."
    )
    return augmented, [], status, None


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
    role = _vision_role()
    model_id = (
        (vision_model_id or "").strip()
        or (role[1] if role else "")
        or config.VISION_MODEL_ID.strip()
    )
    if not model_id:
        return user_text, "MAGENT_VISION_MODEL_ID is not set"

    if config.VISION_LM_HOST or role is not None:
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

    from magent.core.intent_signals import user_visual_recreate_intent
    from magent.core.visual_recreate import (
        CROP_INSTRUCTION,
        DESIGN_SPEC_INSTRUCTION,
        describe_region_crops,
        merge_design_spec,
    )

    recreate = user_visual_recreate_intent(user_text)
    paths = downscale_images_for_vision(
        image_paths, max_edge=config.VISION_DESCRIBE_MAX_EDGE
    )
    instruction = DESIGN_SPEC_INSTRUCTION if recreate else _DESCRIBE_INSTRUCTION
    prompt = f"{instruction}\n\nUser message:\n{user_text.strip()}"
    content = build_user_content(prompt, paths)
    client = create_vision_client()
    body, err = _vision_text(client, model_id, content)
    if err:
        return user_text, err
    if recreate and image_paths:

        def _describe_crop(label: str, crop_path: Path) -> tuple[str, str | None]:
            crop_prompt = (
                f"{CROP_INSTRUCTION}\n\nCrop: {label}\n\nUser message:\n{user_text.strip()}"
            )
            scaled = downscale_images_for_vision(
                [crop_path], max_edge=config.VISION_DESCRIBE_MAX_EDGE
            )
            return _vision_text(
                client,
                model_id,
                build_user_content(crop_prompt, scaled),
            )

        body = merge_design_spec(
            body,
            describe_region_crops(image_paths[0], describe_crop=_describe_crop),
        )
    cap = (
        config.VISION_RECREATE_SUMMARY_MAX_CHARS
        if recreate
        else config.VISION_SUMMARY_MAX_CHARS
    )
    if cap > 0 and len(body) > cap:
        body = body[: cap - 24] + f"\n…[{len(body) - cap + 24} chars trimmed]"
    names = ", ".join(p.name for p in image_paths)
    footer = (
        "Use the summary above as the build spec. The coding model did not receive raw images. "
        "Keep every region and primitive."
        if recreate
        else "Use the summary above as ground truth for pixels; the coding model did not receive raw images."
    )
    augmented = (
        f"{user_text.rstrip()}\n\n"
        f"---\n"
        f"[Vision summary of attached image(s): {names}]\n"
        f"{body}\n"
        f"---\n"
        f"{footer}"
    )
    return augmented, None


def _vision_text(client: OpenAI, model_id: str, content: str | list) -> tuple[str, str | None]:
    message, err, _progress = complete_chat(
        client,
        model=model_id,
        messages=[{"role": "user", "content": content}],
        tools=None,
        stream=False,
    )
    if err or message is None:
        return "", err or "vision describe call failed"
    body = strip_think_blocks(message.content or "").strip()
    if not body:
        return "", "vision model returned empty description"
    return body, None