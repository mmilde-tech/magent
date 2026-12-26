# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Switch the running session to another provider (``/provider use`` and Desktop's Providers page).

Same rules as ``magent provider use``: cloud lock, one-time consent per destination, key present. The choice
is saved as ``[default] provider`` in config.toml and applies to the running session at once.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from magent import paths, providers
from magent.providers.registry import ProviderError, check_usable, consent_text, record_consent


@dataclass
class SwitchResult:
    ok: bool
    message: str
    model_id: str | None = None


def all_providers() -> dict[str, providers.Provider]:
    found = providers.configured_providers()
    if not found:
        found = {"local": providers.implicit_provider()}
    return found


def provider_rows() -> list[dict[str, Any]]:
    """Plain data for UIs (no secrets): name, kind, where, local, active, usable problem, consent."""
    try:
        active = providers.active_provider().name
    except ProviderError:
        active = ""
    rows = []
    for name, p in all_providers().items():
        rows.append(
            {
                "name": name,
                "kind": p.kind,
                "where": p.where,
                "model": p.model,
                "local": p.is_local,
                "label": p.label,
                "active": name == active,
                "consent": providers.has_consent(p),
                "problem": check_usable(p) if providers.has_consent(p) or p.is_local else None,
            }
        )
    return rows


def _save_default(name: str, implicit: bool) -> None:
    from magent.core import user_config

    path = paths.user_config_file()
    data = user_config.load(path) if path.is_file() else {}
    default = data.setdefault("default", {})
    if implicit and name not in (data.get("providers") or {}):
        default.pop("provider", None)
    else:
        default["provider"] = name
    user_config.save_data(path, data)


def switch_provider(
    session: Any,
    name: str,
    *,
    confirm: Callable[[str], bool],
    status: Callable[[str], None] | None = None,
) -> SwitchResult:
    """Make ``name`` the active provider for ``session``. ``confirm`` shows the cloud notice (once)."""
    found = all_providers()
    p = found.get(name)
    if p is None:
        return SwitchResult(False, f"No provider '{name}'. Known: {', '.join(found) or 'none'} (see docs/PROVIDERS.md).")
    if not p.is_local:
        if not providers.cloud_allowed():
            return SwitchResult(False, "Cloud providers are turned off on this computer.")
        if not providers.has_consent(p):
            if not confirm(consent_text(p) + "\n\nUse this provider?"):
                return SwitchResult(False, "Not changed.")
            record_consent(p)
    problem = check_usable(p)
    if problem:
        return SwitchResult(False, problem)

    if p.implicit:
        from magent.core import llama_server, lmstudio

        err = llama_server.ensure_all_running(status)
        if err:
            return SwitchResult(False, err)
        model_id = lmstudio.pick_model_id(None) if lmstudio.is_reachable() else None
    else:
        from magent.core.startup import _provider_model

        online, model_id = _provider_model(p, None)
        if not online:
            return SwitchResult(False, f"Cannot reach provider '{name}' at {p.where}.")
    if not model_id:
        return SwitchResult(False, f"Provider '{name}' has no model: set model = \"...\" in its config.toml entry.")

    _save_default(name, p.implicit)
    # The env var outranks config.toml; keep this process on the user's new choice.
    if os.environ.get("MAGENT_PROVIDER", "").strip():
        if p.implicit and name not in providers.configured_providers():
            os.environ.pop("MAGENT_PROVIDER", None)
        else:
            os.environ["MAGENT_PROVIDER"] = name
    from magent.providers.model_info import clear_cache

    clear_cache()
    session.client = providers.create_client(p)
    session.model_id = model_id
    session.refresh_system_prompt()
    return SwitchResult(True, f"Provider: {name} ({p.label}), model {model_id}.", model_id)
