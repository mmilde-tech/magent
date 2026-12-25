# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Lightweight model-specific prompt and sampling hints (toggle: MODEL_PROFILES_ENABLED)."""

from __future__ import annotations

from dataclasses import dataclass

from magent import config


@dataclass(frozen=True)
class ModelProfile:
    key: str
    prompt_addon: str
    temperature: float | None = None
    # Hybrid thinking models: think on planning/recovery steps only (core/thinking_policy.py).
    adaptive_thinking: bool = False
    # Sampling for steps that think; non-thinking steps use temperature/top_p.
    thinking_temperature: float | None = None
    thinking_top_p: float | None = None
    top_p: float | None = None
    top_k: int | None = None


def _match_key(model_id: str) -> str:
    low = model_id.lower()
    if "qwen4" in low or ("qwen" in low and "35b" in low and "a3b" in low):
        return "qwen4"
    if "qwen" in low and "coder" in low:
        return "qwen_coder"
    if "qwen" in low:
        return "qwen"
    if "deepseek" in low and "coder" in low:
        return "deepseek_coder"
    if "deepseek" in low:
        return "deepseek"
    if "gemma" in low:
        return "gemma"
    if "codestral" in low or "starcoder" in low:
        return "coder_generic"
    return "default"


_PROFILES: dict[str, ModelProfile] = {
    "default": ModelProfile(
        key="default",
        prompt_addon="",
    ),
    "qwen_coder": ModelProfile(
        key="qwen_coder",
        temperature=0.25,
        prompt_addon=(
            "\n## Model profile (Qwen Coder)\n"
            "- Use edit_file after read_file; tool JSON is usually reliable.\n"
            "- For new pages: create index.html with write_file before polishing CSS tokens.\n"
        ),
    ),
    "qwen4": ModelProfile(
        key="qwen4",
        temperature=0.3,
        top_p=0.8,
        top_k=20,
        adaptive_thinking=True,
        # Qwen model cards advise against low temperatures while thinking (repetition loops).
        thinking_temperature=0.6,
        thinking_top_p=0.95,
        prompt_addon=(
            "\n## Model profile (Qwen4)\n"
            "- Keep reasoning short: decide the next tool call, then make it.\n"
            "- Use edit_file after read_file; call several independent reads in one step.\n"
            "- For new pages: create index.html with write_file before polishing CSS tokens.\n"
        ),
    ),
    "qwen": ModelProfile(
        key="qwen",
        temperature=0.3,
        prompt_addon=(
            "\n## Model profile (Qwen)\n"
            "- Finish structural files (index.html) before micro-editing design tokens.\n"
            "- Use write_file for new HTML; use edit_file with short old_string snippets.\n"
        ),
    ),
    "gemma": ModelProfile(
        key="gemma",
        temperature=0.2,
        prompt_addon=(
            "\n## Model profile (Gemma — smaller / general)\n"
            "- Keep tool steps small.\n"
            "- Do not loop on css/tokens — create or update index.html first when the user asked for a page.\n"
            "- If edit_file fails twice on the same file, switch to write_file for that path.\n"
        ),
    ),
    "deepseek_coder": ModelProfile(
        key="deepseek_coder",
        temperature=0.25,
        prompt_addon=(
            "\n## Model profile (DeepSeek Coder)\n"
            "- Surgical edits: read_file → edit_file; avoid whole-file churn.\n"
        ),
    ),
    "deepseek": ModelProfile(
        key="deepseek",
        temperature=0.3,
        prompt_addon="\n## Model profile (DeepSeek)\n- Verify paths on disk before claiming done.\n",
    ),
    "coder_generic": ModelProfile(
        key="coder_generic",
        temperature=0.3,
        prompt_addon="\n## Model profile (coder)\n- Tool calls over long chat-only diffs.\n",
    ),
}


def resolve_model_profile(model_id: str | None) -> ModelProfile:
    if not model_id:
        return _PROFILES["default"]
    key = _match_key(model_id)
    return _PROFILES.get(key, _PROFILES["default"])


def profile_prompt_addon(model_id: str | None) -> str:
    if not config.MODEL_PROFILES_ENABLED:
        return ""
    return resolve_model_profile(model_id).prompt_addon


def adaptive_thinking_profile(model_id: str | None) -> ModelProfile | None:
    """The profile when it switches thinking per step, else None."""
    if not config.MODEL_PROFILES_ENABLED or not config.ADAPTIVE_THINKING_ENABLED:
        return None
    prof = resolve_model_profile(model_id)
    return prof if prof.adaptive_thinking else None


def profile_temperature(model_id: str | None) -> float | None:
    if not config.MODEL_PROFILES_ENABLED:
        return None
    prof = resolve_model_profile(model_id)
    return prof.temperature