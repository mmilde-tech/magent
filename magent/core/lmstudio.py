# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""LM Studio discovery and health checks (patterns from gemma_to_comfyui)."""

from __future__ import annotations

import json
from functools import lru_cache
import urllib.error
import urllib.request
from dataclasses import dataclass

from magent import config as _config
from magent.config import LLM_TIMEOUT_SEC

LLM_TIMEOUT = LLM_TIMEOUT_SEC


@dataclass(frozen=True)
class LlmInfo:
    id: str
    loaded: bool
    kind: str = "llm"
    capabilities: tuple[str, ...] = ()


def _get(url: str, timeout: int = 10) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read())


def _post(url: str, body: dict, timeout: int = 600) -> dict:
    payload = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        return json.loads(raw) if raw else {}


def _llama_catalog_llms() -> list[LlmInfo] | None:
    """Registered local GGUFs for the model menu (llama-server, multi-model)."""
    from magent import config

    if not config.LLAMA_SERVER_ENABLED:
        return None
    from magent.core.coder_model_catalog import catalog_entries

    entries = catalog_entries()
    if len(entries) < 2:
        return None
    loaded_id: str | None = None
    try:
        data = _get(f"{_config.LM_STUDIO_HOST}/v1/models", timeout=3).get("data") or []
        if data:
            loaded_id = str(data[0].get("id", ""))
    except Exception:
        pass
    return [
        LlmInfo(
            id=e.id,
            loaded=loaded_id == e.id if loaded_id else False,
            kind="llm",
            capabilities=(),
        )
        for e in entries
    ]


def list_llms() -> list[LlmInfo]:
    """Chat models as id + loaded flag; skip embedding models."""
    catalog = _llama_catalog_llms()
    if catalog is not None:
        return catalog
    try:
        data = _get(f"{_config.LM_STUDIO_HOST}/api/v0/models", timeout=3)["data"]
        return [
            LlmInfo(
                id=m["id"],
                loaded=m.get("state") == "loaded",
                kind=str(m.get("type", "llm")),
                capabilities=tuple(m.get("capabilities") or ()),
            )
            for m in data
            if m.get("type") != "embeddings"
        ]
    except Exception:
        # OpenAI-compatible servers (llama-server, vLLM) only list models they serve.
        data = _get(f"{_config.LM_STUDIO_HOST}/v1/models", timeout=3)["data"]
        return [
            LlmInfo(id=m["id"], loaded=True, kind="llm", capabilities=())
            for m in data
            if "embed" not in m["id"].lower()
        ]


def llm_detail(model_id: str) -> LlmInfo | None:
    for m in list_llms():
        if m.id == model_id:
            return m
    return None


@lru_cache(maxsize=32)
def model_context_tokens(model_id: str) -> int | None:
    """Loaded/active model context length from LM Studio v0 API when available."""
    try:
        data = _get(f"{_config.LM_STUDIO_HOST}/api/v0/models", timeout=3).get("data") or []
    except Exception:
        return _llama_server_context_tokens()
    for m in data:
        if m.get("id") != model_id:
            continue
        for key in (
            "loaded_context_length",
            "loadedContextLength",
            "max_context_length",
            "context_length",
            "n_ctx",
            "maxContextLength",
        ):
            val = m.get(key)
            if val is not None:
                try:
                    return int(val)
                except (TypeError, ValueError):
                    continue
    return None


def _llama_server_context_tokens() -> int | None:
    try:
        props = _get(f"{_config.LM_STUDIO_HOST}/props", timeout=3)
        return int(props["default_generation_settings"]["n_ctx"])
    except Exception:
        return None


def default_llm(llms: list[LlmInfo]) -> LlmInfo | None:
    if not llms:
        return None
    return next((m for m in llms if m.loaded), llms[0])


def resolve_llm_choice(choice: str, llms: list[LlmInfo]) -> str:
    """Exact id, 1-based index, or unique substring match."""
    ids = [m.id for m in llms]
    if choice in ids:
        return choice
    if choice.isdigit() and 1 <= int(choice) <= len(ids):
        return ids[int(choice) - 1]
    needle = choice.lower()
    matches = [m.id for m in llms if needle in m.id.lower()]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(f"'{choice}' matches several models: {', '.join(matches)}")
    raise ValueError(f"Model '{choice}' not found.")


def is_reachable() -> bool:
    try:
        list_llms()
        return True
    except (urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError):
        return False


def pick_model_id(preferred: str | None) -> str | None:
    """Return model id to use, or None if LM Studio is offline."""
    try:
        llms = list_llms()
    except Exception:
        return None
    if not llms:
        return None
    if preferred:
        return resolve_llm_choice(preferred, llms)
    default = default_llm(llms)
    return default.id if default else None


def load_model(model_id: str, *, timeout: int = 600) -> None:
    """Ask LM Studio to load a model (same as loading from the Developer UI)."""
    errors: list[str] = []
    for path in ("/api/v1/models/load", "/api/v0/models/load"):
        try:
            _post(f"{_config.LM_STUDIO_HOST}{path}", {"model": model_id}, timeout=timeout)
            return
        except Exception as exc:
            errors.append(f"{path}: {exc}")
    raise RuntimeError("; ".join(errors))


def _managed_server() -> bool:
    """True for llama-server / LM Studio set up via MAGENT_* (model listing and loading apply). A configured
    provider (Ollama, vLLM, cloud ...) manages its own models."""
    try:
        from magent.providers import active_provider

        return active_provider().implicit
    except Exception:
        return True


def ensure_model_loaded(model_id: str) -> None:
    """Load the model if LM Studio does not already have it in memory."""
    from magent import config

    if not _managed_server():
        return

    if config.LLAMA_SERVER_ENABLED:
        from magent.core.coder_model_catalog import entry_for_id
        from magent.core import llama_server

        entry = entry_for_id(model_id)
        if entry is not None:
            if entry.path.resolve() != llama_server.coder_model_path().resolve():
                err = llama_server.switch_coder_model(entry.path)
                if err:
                    raise RuntimeError(err)
            return
    try:
        llms = list_llms()
    except Exception as exc:
        raise RuntimeError(f"Cannot list models: {exc}") from exc
    if any(m.id == model_id and m.loaded for m in llms):
        return
    if not any(m.id == model_id for m in llms):
        from magent import config

        raise ValueError(
            f"Model '{model_id}' is not installed on {config.MODEL_SERVER_NAME}."
        )
    load_model(model_id)


def reconcile_model_choice(session_model_id: str) -> tuple[str, str | None]:
    """
    Resolve the session model against the model server.

    When the user picks a model via `/model` or Desktop, keep that id and let
    ensure_model_loaded() swap weights. Only fall back to a different id when the
    session id is unknown to the server.

    Returns (model_id_to_use, optional status message for the user).
    """
    from magent import config

    if not _managed_server():
        return session_model_id, None
    server = config.MODEL_SERVER_NAME
    try:
        llms = list_llms()
    except Exception:
        return session_model_id, None

    known = {m.id for m in llms}
    if session_model_id not in known:
        loaded = [m.id for m in llms if m.loaded]
        if len(loaded) == 1:
            return loaded[0], (
                f"Agent model '{session_model_id}' is not on {server} — "
                f"switching to {loaded[0]}."
            )
        return session_model_id, (
            f"Agent model '{session_model_id}' is not on {server}. "
            "Use `/model` to pick an installed model."
        )

    loaded = [m.id for m in llms if m.loaded]
    if session_model_id in loaded or not loaded:
        return session_model_id, None

    if len(loaded) == 1:
        only = loaded[0]
        return session_model_id, (
            f"Loading {session_model_id} (replacing {only} on {server})."
        )

    loaded_preview = ", ".join(loaded[:3])
    if len(loaded) > 3:
        loaded_preview += ", …"
    return session_model_id, (
        f"Loading {session_model_id} "
        f"({loaded_preview} currently in memory on {server})."
    )
