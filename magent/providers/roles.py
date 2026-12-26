# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Roles: which provider/model does side jobs.

``[roles]`` in config.toml::

    [roles]
    compact = { provider = "local" }                              # context summaries
    vision  = { provider = "claude", model = "claude-haiku-5-5" } # describes images for a text-only model

A role without an entry uses the main provider and model. A role whose provider may not be used (cloud
lock, no consent, no key) also falls back to the main one — a side job never sends data somewhere the user
has not allowed.
"""

from __future__ import annotations

import threading
from typing import Any

from magent.providers.base import Provider

ROLES = ("compact", "vision")
_clients: dict[tuple[str, str], Any] = {}
_lock = threading.Lock()


def role_entry(role: str) -> dict[str, str] | None:
    from magent.providers.registry import _config_data

    roles = _config_data().get("roles")
    entry = roles.get(role) if isinstance(roles, dict) else None
    if not isinstance(entry, dict) or not entry.get("provider"):
        return None
    return {k: str(v) for k, v in entry.items() if v is not None}


def role_provider(role: str) -> tuple[Provider, str] | None:
    """(provider, model) for a configured and usable role, else None."""
    entry = role_entry(role)
    if entry is None:
        return None
    from magent.providers.registry import check_usable, configured_providers, implicit_provider

    name = entry["provider"]
    found = configured_providers()
    provider = found.get(name) or (implicit_provider(name) if name == "local" and not found else None)
    if provider is None or check_usable(provider):
        return None
    model = entry.get("model") or provider.model
    if not model and provider.kind == "anthropic":
        from magent.providers.anthropic_adapter import default_model

        model = default_model(provider.platform)
    if not model and provider.implicit:
        from magent.core import lmstudio

        try:
            model = lmstudio.pick_model_id(None)
        except Exception:
            model = ""
    if not model:
        return None
    return provider, model


def role_client(role: str, default_client: Any, default_model: str) -> tuple[Any, str]:
    """Client and model for ``role``; the main ones when the role is not set (or not usable)."""
    target = role_provider(role)
    if target is None:
        return default_client, default_model
    provider, model = target
    from magent.providers.registry import create_client

    key = (role, f"{provider.name}|{provider.kind}|{provider.base_url}|{provider.platform}")
    with _lock:
        client = _clients.get(key)
        if client is None:
            client = create_client(provider)
            _clients[key] = client
    return client, model


def clear_clients() -> None:
    with _lock:
        _clients.clear()
