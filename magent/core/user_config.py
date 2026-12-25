# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Per-user ``config.toml`` written by ``magent setup`` (Windows, macOS, Linux).

Precedence for every value: process environment → Windows user environment (``setx``) → portable kit →
``config.toml`` → built-in default. The file never holds secrets (API keys go to the OS keychain, Phase 3).

Shape (other provider kinds are read by ``magent/providers``; see docs/PROVIDERS.md)::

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
    name = os.environ.get("MAGENT_PROVIDER", "").strip() or str(default.get("provider") or "local")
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


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{_toml_key(k)} = {_toml_value(v)}" for k, v in value.items()) + " }"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    return _toml_str(str(value))


def _toml_key(key: Any) -> str:
    k = str(key)
    return k if k and all(c.isalnum() or c in "-_" for c in k) else _toml_str(k)


def dumps(data: dict[str, Any], *, comment: str = "") -> str:
    """TOML for config.toml: scalars, then one table per dict (``[providers.local]``); deeper dicts inline."""
    lines: list[str] = [f"# {ln}" for ln in comment.splitlines()] + ([""] if comment else [])

    def table(prefix: str, body: dict[str, Any]) -> None:
        scalars = {k: v for k, v in body.items() if not isinstance(v, dict)}
        subs = {k: v for k, v in body.items() if isinstance(v, dict)}
        nested_tables = prefix.count(".") == 0 and prefix in ("providers", "roles")
        if scalars or not subs or not nested_tables:
            if prefix:
                lines.append(f"[{prefix}]")
            for k, v in scalars.items():
                lines.append(f"{_toml_key(k)} = {_toml_value(v)}")
            if not nested_tables:
                for k, v in subs.items():
                    lines.append(f"{_toml_key(k)} = {_toml_value(v)}")
                lines.append("")
                return
            lines.append("")
        for k, v in subs.items():
            table(f"{prefix}.{_toml_key(k)}", v)

    top = {k: v for k, v in data.items() if not isinstance(v, dict)}
    for k, v in top.items():
        lines.append(f"{_toml_key(k)} = {_toml_value(v)}")
    if top:
        lines.append("")
    for k, v in data.items():
        if isinstance(v, dict):
            table(_toml_key(k), v)
    return "\n".join(lines).rstrip() + "\n"


def save_data(path: Path, data: dict[str, Any], *, comment: str = "") -> Path:
    """Write ``config.toml`` from a dict; the previous file is kept as ``config.toml.bak``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        path.replace(path.with_suffix(path.suffix + ".bak"))
    path.write_text(dumps(data, comment=comment), encoding="utf-8")
    return path


def render(llama: dict[str, str], env: dict[str, str] | None = None, *, comment: str = "") -> str:
    data: dict[str, Any] = {"default": {"provider": "local"}, "providers": {"local": _llama_entry(llama)}}
    if env:
        data["env"] = dict(sorted(env.items()))
    return dumps(data, comment=comment)


def _llama_entry(llama: dict[str, str]) -> dict[str, Any]:
    entry: dict[str, Any] = {"kind": "llama-server"}
    for key, _env in _LLAMA_KEYS:
        if llama.get(key):
            entry[key] = str(llama[key])
    return entry


def save(path: Path, llama: dict[str, str], env: dict[str, str] | None = None, *, comment: str = "") -> Path:
    """Write the local llama-server provider into ``config.toml``, keeping other providers and settings."""
    data: dict[str, Any] = {}
    if path.is_file():
        try:
            data = load(path)
        except (OSError, tomllib.TOMLDecodeError):
            data = {}
    default = data.setdefault("default", {})
    default.setdefault("provider", "local")
    data.setdefault("providers", {})["local"] = _llama_entry(llama)
    if env:
        data.setdefault("env", {}).update(env)
    return save_data(path, data, comment=comment)
