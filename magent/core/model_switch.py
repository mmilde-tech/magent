# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — list/switch models (llama-server catalog + LM Studio)

from __future__ import annotations

from typing import Any

from magent.core import lmstudio
from magent.core.coder_model_catalog import catalog_entries, entry_for_id
from magent.core.execution_loop import AgentSession


def list_models_payload(current_id: str) -> dict[str, Any]:
    from magent.core import llama_server
    from magent.core.user_settings import load_and_apply

    from magent import config

    load_and_apply()
    config.refresh_vision_settings()

    if config.LLAMA_SERVER_ENABLED and len(catalog_entries()) > 1:
        return _list_llama_catalog(current_id)

    coder_health = llama_server._health_status(config.LM_STUDIO_HOST)
    if coder_health == 200:
        prep_err = None
    else:
        prep_err = llama_server.ensure_all_running()
    if prep_err:
        return {"error": prep_err, "models": []}
    try:
        llms = lmstudio.list_llms()
    except Exception as exc:
        return {"error": str(exc), "models": []}
    return {
        "models": [
            {
                "id": m.id,
                "loaded": m.loaded,
                "current": m.id == current_id,
            }
            for m in llms
        ],
        "current": current_id,
    }


def _list_llama_catalog(current_id: str) -> dict[str, Any]:
    from magent.core import llama_server

    from magent import config

    loaded_id: str | None = None
    try:
        llms = lmstudio.list_llms()
        if llms:
            loaded_id = llms[0].id
    except Exception:
        pass

    rows = []
    for e in catalog_entries():
        rows.append(
            {
                "id": e.id,
                "loaded": loaded_id == e.id if loaded_id else False,
                "current": e.id == current_id,
            }
        )
    err: str | None = None
    if not loaded_id and llama_server._health_status(config.LM_STUDIO_HOST) is None:
        err = llama_server.ensure_all_running()
    return {"models": rows, "current": current_id, **({"error": err} if err else {})}


def switch_session_model(session: AgentSession, model_id: str) -> str | None:
    from magent import config
    from magent.core import llama_server

    if getattr(session, "active_turns", 0) > 0:
        return (
            "Cannot switch model while a turn is running — wait for it to finish or cancel."
        )

    if config.LLAMA_SERVER_ENABLED:
        entry = entry_for_id(model_id)
        if entry is None:
            try:
                llms = lmstudio.list_llms()
                new_id = lmstudio.resolve_llm_choice(model_id, llms)
            except ValueError as exc:
                return str(exc)
            entry = entry_for_id(new_id)
            if entry is None:
                session.model_id = new_id
                session.persist()
                return None
        if entry.path.resolve() != llama_server.coder_model_path().resolve():
            err = llama_server.switch_coder_model(entry.path)
            if err:
                return err
        session.model_id = entry.id
        session.persist()
        return None

    try:
        llms = lmstudio.list_llms()
        new_id = lmstudio.resolve_llm_choice(model_id, llms)
    except Exception as exc:
        return str(exc)
    session.model_id = new_id
    try:
        lmstudio.ensure_model_loaded(new_id)
    except Exception as exc:
        return str(exc)
    session.persist()
    return None