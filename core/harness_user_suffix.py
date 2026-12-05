# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Ephemeral [mAgent …] blocks appended to user turns — strip from history so scope does not linger."""

from __future__ import annotations

from typing import Any

# All turn_setup harness blocks start here (see build_user_message_content).
_HARNESS_USER_SUFFIX_MARK = "\n\n---\n[mAgent"


def strip_harness_user_suffixes(text: str) -> str:
    """Return the user's message without mAgent-injected turn suffixes."""
    if not text or _HARNESS_USER_SUFFIX_MARK not in text:
        return text
    idx = text.find(_HARNESS_USER_SUFFIX_MARK)
    return text[:idx].rstrip()


def strip_harness_from_user_message(content: Any) -> Any:
    if isinstance(content, str):
        return strip_harness_user_suffixes(content)
    if isinstance(content, list):
        out: list[Any] = []
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text":
                t = part.get("text")
                if isinstance(t, str):
                    part = {**part, "text": strip_harness_user_suffixes(t)}
            out.append(part)
        return out
    return content


def strip_harness_suffixes_from_prior_user_messages(messages: list[dict[str, Any]]) -> None:
    """In-place: drop harness suffixes from every user message except the last user turn."""
    last_user_idx = -1
    for i, m in enumerate(messages):
        if m.get("role") == "user":
            last_user_idx = i
    if last_user_idx < 0:
        return
    for i, m in enumerate(messages):
        if m.get("role") != "user" or i == last_user_idx:
            continue
        m["content"] = strip_harness_from_user_message(m.get("content"))


def strip_harness_suffixes_from_all_user_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copy messages with harness suffixes removed from all user roles (persist / resume)."""
    out: list[dict[str, Any]] = []
    for m in messages:
        if not isinstance(m, dict):
            continue
        m2 = dict(m)
        if m2.get("role") == "user":
            m2["content"] = strip_harness_from_user_message(m2.get("content"))
        out.append(m2)
    return out