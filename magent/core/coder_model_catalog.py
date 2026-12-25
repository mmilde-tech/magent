# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — registered local coder GGUFs for llama-server model menu

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from magent import config

CATALOG_FILE = config.AGENT_STATE_DIR / "coder_models.json"
ACTIVE_FILE = config.AGENT_STATE_DIR / "active_coder_model.json"


@dataclass(frozen=True)
class CoderModelEntry:
    id: str
    path: Path

    @staticmethod
    def from_path(path: Path) -> CoderModelEntry:
        p = path.resolve()
        return CoderModelEntry(id=p.stem.lower(), path=p)


def _split_paths(raw: str) -> list[str]:
    sep = ";" if os.name == "nt" else ":"
    parts = [p.strip().strip('"') for p in raw.replace("\n", sep).split(sep)]
    return [p for p in parts if p]


def _paths_from_json() -> list[Path]:
    if not CATALOG_FILE.is_file():
        return []
    try:
        data = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, dict):
        return []
    raw_paths = data.get("paths") or data.get("models") or []
    if not isinstance(raw_paths, list):
        return []
    out: list[Path] = []
    for item in raw_paths:
        if isinstance(item, str) and item.strip():
            out.append(Path(item.strip().strip('"')))
        elif isinstance(item, dict) and item.get("path"):
            out.append(Path(str(item["path"]).strip().strip('"')))
    return out


def registered_coder_paths() -> list[Path]:
    """Unique existing .gguf paths for the model menu (llama-server mode)."""
    seen: set[str] = set()
    ordered: list[Path] = []

    def add(path: Path) -> None:
        p = path.expanduser()
        if p.suffix.lower() != ".gguf":
            return
        key = str(p.resolve()) if p.is_file() else str(p)
        if key in seen:
            return
        seen.add(key)
        if p.is_file():
            ordered.append(p.resolve())

    for p in _paths_from_json():
        add(p)
    env_extra = os.environ.get("MAGENT_CODER_MODELS", "").strip()
    if env_extra:
        for part in _split_paths(env_extra):
            add(Path(part))
    primary = config.LLAMA_MODEL_PATH.strip().strip('"')
    if primary:
        add(Path(primary))
    return ordered


def catalog_entries() -> list[CoderModelEntry]:
    return [CoderModelEntry.from_path(p) for p in registered_coder_paths()]


def entry_for_id(model_id: str) -> CoderModelEntry | None:
    needle = model_id.lower()
    for e in catalog_entries():
        if e.id == needle:
            return e
    matches = [e for e in catalog_entries() if needle in e.id]
    if len(matches) == 1:
        return matches[0]
    return None


def load_persisted_active_path() -> Path | None:
    if not ACTIVE_FILE.is_file():
        return None
    try:
        data = json.loads(ACTIVE_FILE.read_text(encoding="utf-8"))
        raw = str(data.get("path", "") or "").strip().strip('"')
        if not raw:
            return None
        p = Path(raw)
        return p.resolve() if p.is_file() else None
    except (OSError, json.JSONDecodeError):
        return None


def persist_active_path(path: Path) -> None:
    config.AGENT_STATE_DIR.mkdir(parents=True, exist_ok=True)
    ACTIVE_FILE.write_text(
        json.dumps({"path": str(path.resolve())}, indent=2),
        encoding="utf-8",
    )