# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Per-user ``config.toml`` written by ``magent setup`` (Windows, macOS, Linux).

Precedence for every value: process environment → Windows user environment (``setx``) → portable kit →
``config.toml`` → built-in default. The file never holds secrets (API keys go to the OS keychain, Phase 3).

Shape (the ``[providers.*]`` layout is the Phase 3 design; only ``llama-server`` is read today)::

    [default]
    provider = "local"

    [providers.local]
    kind = "llama-server"
    server = "/path/to/llama-server"
    model = "/path/to/model.gguf"
    args = "--jinja -c 32768 ..."
    host = "http://127.0.0.1:8080"

    [env]                 # any other MAGENT_* setting
    MAGENT_MAX_AGENT_ITERATIONS = "50"
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from magent.platform.env import user_env

_LLAMA_KEYS = (
    ("server", "MAGENT_LLAMA_SERVER"),
    ("model", "MAGENT_LLAMA_MODEL"),
    ("args", "MAGENT_LLAMA_ARGS"),
    ("host", "MAGENT_LM_STUDIO_HOST"),
    ("vision_model", "MAGENT_VISION_LLAMA_MODEL"),
    ("vision_mmproj", "MAGENT_VISION_MMPROJ"),
)
# Values that must never come from a file other code may sync or share.
_SECRET_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD")


@dataclass
class UserConfigResult:
    path: Path
    loaded: bool
    applied: dict[str, str] = field(default_factory=dict)
    error: str = ""


def load(path: Path) -> dict[str, Any]:
    with path.open("rb") as fh:
        return tomllib.load(fh)


def env_from_config(data: dict[str, Any]) -> dict[str, str]:
    """MAGENT_* values a config file asks for (before precedence is applied)."""
    out: dict[str, str] = {}
    default = data.get("default") if isinstance(data.get("default"), dict) else {}
    providers = data.get("providers") if isinstance(data.get("providers"), dict) else {}
    name = str(default.get("provider") or "local")
    prov = providers.get(name) if isinstance(providers.get(name), dict) else {}
    if prov and str(prov.get("kind", "llama-server")) == "llama-server":
        for key, env_name in _LLAMA_KEYS:
            val = prov.get(key)
            if val not in (None, ""):
                out[env_name] = str(val)
    env = data.get("env") if isinstance(data.get("env"), dict) else {}
    for key, val in env.items():
        k = str(key).strip().upper()
        if not k.startswith("MAGENT_") or any(h in k for h in _SECRET_HINTS):
            continue
        if val is None:
            continue
        out[k] = str(val).lower() if isinstance(val, bool) else str(val)
    return out


def apply(path: Path) -> UserConfigResult:
    """Set MAGENT_* from ``path`` where nothing with higher precedence set them."""
    result = UserConfigResult(path=path, loaded=False)
    if not path.is_file():
        return result
    try:
        data = load(path)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        result.error = f"{path}: {exc}"
        return result
    result.loaded = True
    for env_name, value in env_from_config(data).items():
        if user_env(env_name):
            continue
        os.environ[env_name] = value
        result.applied[env_name] = value
    return result


def _toml_str(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{escaped}"'


def render(llama: dict[str, str], env: dict[str, str] | None = None, *, comment: str = "") -> str:
    lines = []
    if comment:
        lines += [f"# {ln}" for ln in comment.splitlines()] + [""]
    lines += ["[default]", 'provider = "local"', "", "[providers.local]", 'kind = "llama-server"']
    for key, _env in _LLAMA_KEYS:
        if llama.get(key):
            lines.append(f"{key} = {_toml_str(str(llama[key]))}")
    if env:
        lines += ["", "[env]"]
        for k, v in sorted(env.items()):
            lines.append(f"{k} = {_toml_str(str(v))}")
    return "\n".join(lines) + "\n"


def save(path: Path, llama: dict[str, str], env: dict[str, str] | None = None, *, comment: str = "") -> Path:
    """Write ``config.toml``; the previous file is kept as ``config.toml.bak``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        path.replace(path.with_suffix(path.suffix + ".bak"))
    path.write_text(render(llama, env, comment=comment), encoding="utf-8")
    return path
