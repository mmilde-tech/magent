# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Portable mAgent Kit: magent-kit.json + relative paths (no setx required)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

KIT_CONFIG_FILENAME = "magent-kit.json"
_KIT_ENV_KEYS = (
    ("llama_server", "MAGENT_LLAMA_SERVER"),
    ("coder_model", "MAGENT_LLAMA_MODEL"),
    ("vision_model", "MAGENT_VISION_LLAMA_MODEL"),
    ("vision_mmproj", "MAGENT_VISION_MMPROJ"),
)

KIT_ROOT: Path | None = None
KIT_CONFIG_PATH: Path | None = None


@dataclass(frozen=True)
class KitApplyResult:
    kit_root: Path | None
    config_path: Path | None
    applied: dict[str, str]
    missing: list[str]
    warnings: list[str]


def discover_kit_root(app_dir: Path) -> Path | None:
    """Kit root: MAGENT_KIT_ROOT, parent magent-kit.json, or install-local magent-kit.json."""
    explicit = os.environ.get("MAGENT_KIT_ROOT", "").strip().strip('"')
    if explicit:
        root = Path(explicit).expanduser().resolve()
        if (root / KIT_CONFIG_FILENAME).is_file():
            return root
    parent = app_dir.parent
    if (parent / KIT_CONFIG_FILENAME).is_file():
        return parent.resolve()
    local = app_dir / KIT_CONFIG_FILENAME
    if local.is_file():
        return app_dir.resolve()
    return None


def _resolve_kit_path(root: Path, raw: str) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p.resolve()
    return (root / p).resolve()


def _pick_gguf(directory: Path, *, prefer_substrings: tuple[str, ...] = ()) -> Path | None:
    if not directory.is_dir():
        return None
    candidates = [
        f
        for f in sorted(directory.glob("*.gguf"))
        if f.is_file() and "mmproj" not in f.name.lower()
    ]
    if not candidates:
        return None
    for needle in prefer_substrings:
        key = needle.lower()
        for c in candidates:
            if key in c.name.lower():
                return c
    return candidates[0]


def _resolve_model_ref(root: Path, raw: str, *, prefer: tuple[str, ...] = ()) -> tuple[Path | None, str | None]:
    if not raw:
        return None, None
    path = _resolve_kit_path(root, raw)
    if path.is_file():
        return path, None
    if path.is_dir():
        picked = _pick_gguf(path, prefer_substrings=prefer)
        if picked:
            return picked, f"Using {picked.name} in {path}"
        return None, f"No .gguf found in {path}"
    if path.suffix.lower() == ".gguf":
        return None, f"Model path missing: {path}"
    return None, f"Model path not found: {path}"


def load_kit_config(root: Path) -> dict | None:
    path = root / KIT_CONFIG_FILENAME
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def apply_kit_environment(app_dir: Path) -> KitApplyResult:
    """Set MAGENT_* from magent-kit.json when process env does not already define them."""
    global KIT_ROOT, KIT_CONFIG_PATH

    root = discover_kit_root(app_dir)
    applied: dict[str, str] = {}
    missing: list[str] = []
    warnings: list[str] = []

    KIT_ROOT = root
    KIT_CONFIG_PATH = (root / KIT_CONFIG_FILENAME) if root else None

    if root is None:
        return KitApplyResult(None, None, applied, missing, warnings)

    data = load_kit_config(root)
    if not data:
        warnings.append(f"Could not read {KIT_CONFIG_FILENAME} in {root}")
        return KitApplyResult(root, KIT_CONFIG_PATH, applied, missing, warnings)

    os.environ.setdefault("MAGENT_KIT_ROOT", str(root))

    for json_key, env_key in _KIT_ENV_KEYS:
        if os.environ.get(env_key, "").strip():
            continue
        raw = str(data.get(json_key, "") or "").strip()
        if not raw:
            continue
        if json_key == "llama_server":
            exe = _resolve_kit_path(root, raw)
            if exe.is_file():
                os.environ[env_key] = str(exe)
                applied[env_key] = str(exe)
            else:
                missing.append(f"{json_key} → {exe}")
            continue
        if json_key == "coder_model":
            resolved, note = _resolve_model_ref(root, raw, prefer=("coder", "qwen"))
            if resolved:
                os.environ[env_key] = str(resolved)
                applied[env_key] = str(resolved)
                if note:
                    warnings.append(note)
            else:
                missing.append(note or f"{json_key}: {raw}")
            continue
        if json_key == "vision_model":
            resolved, note = _resolve_model_ref(root, raw, prefer=("vl", "vision"))
            if resolved:
                os.environ[env_key] = str(resolved)
                applied[env_key] = str(resolved)
                if note:
                    warnings.append(note)
            else:
                missing.append(note or f"{json_key}: {raw}")
            continue
        if json_key == "vision_mmproj":
            mm = _resolve_kit_path(root, raw)
            if mm.is_file():
                os.environ[env_key] = str(mm)
                applied[env_key] = str(mm)
            else:
                missing.append(f"{json_key} → {mm}")

    # Auto mmproj beside vision model when kit did not set MMPROJ.
    if (
        not os.environ.get("MAGENT_VISION_MMPROJ", "").strip()
        and os.environ.get("MAGENT_VISION_LLAMA_MODEL", "").strip()
    ):
        sibling = Path(os.environ["MAGENT_VISION_LLAMA_MODEL"]).parent / "mmproj-model-f16.gguf"
        if sibling.is_file():
            os.environ["MAGENT_VISION_MMPROJ"] = str(sibling)
            applied["MAGENT_VISION_MMPROJ"] = str(sibling)

    return KitApplyResult(root, KIT_CONFIG_PATH, applied, missing, warnings)


def doctor_kit_lines() -> list[str]:
    """Health lines for /doctor when a kit config is in use."""
    lines: list[str] = []
    if KIT_ROOT is None:
        lines.append(
            "Kit: no magent-kit.json (optional — see docs/MAGENT_KIT.md)"
        )
        return lines
    lines.append(f"Kit: {KIT_ROOT} ({KIT_CONFIG_FILENAME})")
    for env_key in ("MAGENT_LLAMA_SERVER", "MAGENT_LLAMA_MODEL", "MAGENT_VISION_LLAMA_MODEL"):
        val = os.environ.get(env_key, "").strip()
        if not val:
            lines.append(f"  {env_key}: (not set)")
            continue
        path = Path(val)
        ok = path.is_file()
        lines.append(f"  {env_key}: {'OK' if ok else 'MISSING'} — {val}")
    return lines