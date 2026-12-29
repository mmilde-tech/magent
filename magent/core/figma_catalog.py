# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""The opencode-figma plugin's own tools, hints and skills, read through the bridge.

The plugin has far more tools than fit a local model's context, so a turn is offered a few always,
a core set when the request is about Figma, and groups that match the request. ``figma_call`` reaches
every other tool, and ``figma_tool_info`` shows a tool's full guide.
When the plugin cannot be read, the hand-written schemas in ``figma_tool_schemas`` are used.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from magent import config
from magent.core.figma_config import (
    figma_bridge_script,
    figma_root,
    figma_tools_enabled,
    find_node_executable,
)

META_TOOLS = ("figma_tool_info", "figma_call")
# Offered on every turn while the plugin is on: cheap, and enough to reach everything else.
ALWAYS_TOOLS = ("figma_preflight", "figma_context", *META_TOOLS)
# Added when the request is about Figma: these first, then the request's groups, then CORE_LATE.
CORE_TOOLS = (
    "figma_work_intent",
    "figma_render",
    "figma_set",
    "figma_find",
    "figma_screenshot",
    "figma_lint",
)
CORE_LATE_TOOLS = (
    "figma_recipe",
    "figma_build",
    "figma_create",
    "figma_eval",
    "figma_canvas",
    "figma_connect",
)
# Safe in Ask mode (they only read the file).
READ_TOOLS = frozenset(
    {
        "figma_preflight",
        "figma_context",
        "figma_find",
        "figma_screenshot",
        "figma_lint",
        "figma_analyze",
        "figma_design_analysis",
        "figma_critique",
        "figma_craft_audit",
        "figma_accessibility_audit",
        "figma_tool_info",
    }
)

# Request words → the plugin tools for that kind of work. Names the plugin does not have are skipped.
TOOL_GROUPS: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...] = tuple(
    (re.compile(pattern, re.I), names)
    for pattern, names in (
        (
            r"design\s*system|tokens?\b|variables?\b|themes?\b|dark\s*mode|light\s*mode|shadcn|"
            r"material\s*(design|3|you)|carbon|style\s*guide|component\s*library|palette",
            (
                "figma_ds_setup",
                "figma_ds_showcase",
                "figma_ds_reference",
                "figma_tokens",
                "figma_variable",
                "figma_variable_type",
                "figma_collection",
                "figma_textstyle",
                "figma_component",
            ),
        ),
        (
            r"button|input|card|form|modal|switch|checkbox|component|ui\s*kit|login|sign\s*up|dashboard|"
            r"screen|landing|hero|website|web\s*page|navbar|table",
            ("figma_product", "figma_component", "figma_layout_shell", "figma_layout"),
        ),
        (r"mobile|\bios\b|iphone|android|app\s+screen|tab\s*bar", ("figma_mobile_build",)),
        (
            r"logo|wordmark|lettermark|monogram|emblem|brand",
            ("figma_logo", "figma_logo_design_craft", "figma_brand_profile", "figma_font_pairing"),
        ),
        (r"icons?\b|iconography|pictogram|glyph", ("figma_icon", "figma_icon_craft")),
        (
            r"poster|banner|flyer|social|campaign|\bads?\b|print|invitation|editorial|magazine|cover|"
            r"packaging|label|sticker|moodboard|art\s*direct",
            (
                "figma_art_direction",
                "figma_campaign",
                "figma_campaign_craft",
                "figma_media_preset",
                "figma_design_plan",
                "figma_style_reference",
                "figma_layout_shell",
                "figma_critique",
                "figma_craft_finish",
                "figma_packaging_craft",
            ),
        ),
        (
            r"illustrat|mascot|character|robot|animal|flower|botanical|floral|drawing|sketch|\bink\b|object",
            (
                "figma_illustration_craft",
                "figma_character_design_craft",
                "figma_animal_design_craft",
                "figma_flower_design_craft",
                "figma_botanical_design_craft",
                "figma_object_design_craft",
                "figma_draw_craft",
                "figma_shape_library",
                "figma_shape_compose",
            ),
        ),
        (
            r"glass|gradient|aurora|mesh|texture|shadow|neumorph|material|pattern|seamless|effect",
            (
                "figma_glass",
                "figma_gradient",
                "figma_native_effects",
                "figma_material",
                "figma_material_craft",
                "figma_shading",
                "figma_graphic_pattern",
                "figma_graphic_pattern_craft",
            ),
        ),
        (r"image|photo|picture", ("figma_image_fill", "figma_image_brief", "figma_image_craft")),
        (
            r"review|critique|audit|accessib|a11y|wcag|contrast|quality",
            (
                "figma_critique",
                "figma_craft_audit",
                "figma_accessibility_audit",
                "figma_analyze",
                "figma_design_analysis",
            ),
        ),
        (
            r"typograph|fonts?\b|kinetic|lettering|text\s*styles?",
            ("figma_font_pairing", "figma_font_preflight", "figma_kinetic_type", "figma_textstyle"),
        ),
    )
)

_TOOL_NAME_IN_TEXT = re.compile(r"\bfigma_[a-z0-9_]+\b")
_CACHE_FILE = "figma_catalog.json"
_RECHECK_SEC = 60.0


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def max_tools() -> int:
    return _env_int("MAGENT_FIGMA_MAX_TOOLS", 20)


def hints_max_chars() -> int:
    return _env_int("MAGENT_FIGMA_HINTS_MAX_CHARS", 4000)


@dataclass
class FigmaCatalog:
    tools: dict[str, dict[str, Any]]  # name → {"description", "parameters"}
    version: str = ""
    from_plugin: bool = True
    error: str = ""
    order: list[str] = field(default_factory=list)

    def names(self) -> list[str]:
        return self.order or sorted(self.tools)


_lock = threading.Lock()
_memo: tuple[str, float, FigmaCatalog] | None = None  # (key, checked at, catalog)
_hints_memo: dict[str, list[str]] = {}


def _source_key(root: Path) -> str:
    """Changes when the plugin's code does: version plus the newest source file time."""
    newest = 0.0
    try:
        newest = (root / "package.json").stat().st_mtime
        for dirpath, dirnames, filenames in os.walk(root / "src"):
            dirnames[:] = [d for d in dirnames if d not in ("node_modules", "__pycache__")]
            for name in filenames:
                if name.endswith((".js", ".mjs", ".cjs", ".json")):
                    newest = max(newest, os.stat(os.path.join(dirpath, name)).st_mtime)
    except OSError:
        pass
    return f"{root}|{newest:.0f}"


def run_bridge(command: str, args: dict[str, Any] | None = None, *, timeout: int = 60) -> dict[str, Any]:
    """One bridge command that is not a tool call (describe, hints)."""
    node, root = find_node_executable(), figma_root()
    if not node or root is None:
        return {"success": False, "error": "Figma plugin or Node.js not found."}
    argv = [node, str(figma_bridge_script()), command]
    path = ""
    try:
        if args is not None:
            fd, path = tempfile.mkstemp(prefix="magent-figma-", suffix=".json")
            os.close(fd)
            Path(path).write_text(json.dumps(args), encoding="utf-8")
            argv.append(path)
        proc = subprocess.run(
            argv,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env={**os.environ, "MAGENT_FIGMA_ROOT": str(root)},
            cwd=str(root),
        )
        return json.loads((proc.stdout or "").strip() or "{}") or {
            "success": False,
            "error": (proc.stderr or "").strip()[:500] or f"exit {proc.returncode}",
        }
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        return {"success": False, "error": str(exc)[:500]}
    finally:
        if path:
            Path(path).unlink(missing_ok=True)


def _fallback(error: str) -> FigmaCatalog:
    from magent.core.figma_tool_schemas import FIGMA_TOOL_SCHEMAS

    tools = {
        s["function"]["name"]: {
            "description": s["function"]["description"],
            "parameters": s["function"]["parameters"],
        }
        for s in FIGMA_TOOL_SCHEMAS
    }
    return FigmaCatalog(tools=tools, from_plugin=False, error=error)


def _from_payload(payload: dict[str, Any]) -> FigmaCatalog | None:
    rows = payload.get("tools") if payload.get("success") else None
    if not isinstance(rows, list) or not rows:
        return None
    tools: dict[str, dict[str, Any]] = {}
    for row in rows:
        name = str(row.get("name") or "") if isinstance(row, dict) else ""
        if not name.startswith("figma_") or name in META_TOOLS:
            continue
        params = row.get("parameters")
        tools[name] = {
            "description": str(row.get("description") or "").strip(),
            "parameters": params if isinstance(params, dict) else {"type": "object", "properties": {}},
        }
    if not tools:
        return None
    return FigmaCatalog(tools=tools, version=str(payload.get("version") or ""), order=sorted(tools))


def load_catalog(*, refresh: bool = False) -> FigmaCatalog | None:
    """The plugin's tools, or None when the Figma tools are off. Never raises."""
    global _memo
    if not figma_tools_enabled():
        return None
    root = figma_root()
    if root is None:
        return None
    now = time.monotonic()
    with _lock:
        if _memo and not refresh and now - _memo[1] < _RECHECK_SEC and _memo[0].startswith(f"{root}|"):
            return _memo[2]
        key = _source_key(root)
        if _memo and not refresh and _memo[0] == key:
            _memo = (key, now, _memo[2])
            return _memo[2]
        cache = config.AGENT_STATE_DIR / _CACHE_FILE
        catalog: FigmaCatalog | None = None
        if not refresh:
            try:
                saved = json.loads(cache.read_text(encoding="utf-8"))
                if saved.get("key") == key:
                    catalog = _from_payload({"success": True, **saved})
            except (OSError, ValueError, AttributeError):
                catalog = None
        if catalog is None:
            payload = run_bridge("describe", timeout=90)
            catalog = _from_payload(payload)
            if catalog is not None:
                try:
                    cache.parent.mkdir(parents=True, exist_ok=True)
                    cache.write_text(
                        json.dumps({"key": key, "version": catalog.version, "tools": [
                            {"name": n, **catalog.tools[n]} for n in catalog.names()
                        ]}),
                        encoding="utf-8",
                    )
                except OSError:
                    pass
            else:
                catalog = _fallback(str(payload.get("error") or "describe failed"))
        _memo = (key, now, catalog)
        return catalog


def all_tool_names() -> frozenset[str]:
    cat = load_catalog()
    return frozenset(cat.tools) | frozenset(META_TOOLS) if cat else frozenset()


def _meta_schemas() -> dict[str, dict[str, Any]]:
    return {
        "figma_tool_info": {
            "description": (
                "List every Figma plugin tool (no name), or show one tool's full guide and arguments. "
                "Use before figma_call, or when a figma_* tool's short description is not enough."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Tool name, e.g. figma_ds_setup. Empty: list all."}
                },
                "required": [],
            },
        },
        "figma_call": {
            "description": (
                "Run any Figma plugin tool by name — also the ones not in your tool list "
                "(see figma_tool_info). Same result as calling that tool directly."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Plugin tool name, e.g. figma_logo"},
                    "args": {"type": "object", "description": "That tool's arguments"},
                },
                "required": ["name"],
            },
        },
    }


MAX_OFFERED_ARGS = 12
# The plugin opens many descriptions with the same "no manual tutorials" line; the hints say it once.
_BOILERPLATE_LINE = re.compile(r"^\s*FORBIDDEN:[^\n]*\n+", re.I)


def _schema(name: str, spec: dict[str, Any]) -> dict[str, Any]:
    """Tool schema as offered: required arguments plus the first few (authors list the main ones first).
    Other arguments are still accepted; figma_tool_info shows them all."""
    raw = spec.get("parameters") if isinstance(spec.get("parameters"), dict) else {}
    params: dict[str, Any] = {"type": "object", "properties": {}, **raw}
    desc = _BOILERPLATE_LINE.sub("", str(spec.get("description") or name)).strip() or name
    props = params.get("properties")
    if isinstance(props, dict) and len(props) > MAX_OFFERED_ARGS:
        required = [k for k in params.get("required") or [] if k in props]
        keep = required + [k for k in props if k not in required][: max(0, MAX_OFFERED_ARGS - len(required))]
        params["properties"] = {k: props[k] for k in props if k in keep}
        params["additionalProperties"] = True
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": params}}


def tool_names_for_request(
    catalog: FigmaCatalog,
    request: str,
    *,
    figma_turn: bool,
    read_only: bool = False,
    extra_text: str = "",
) -> list[str]:
    """Which plugin tools to offer, most important first, at most ``max_tools()``."""
    have = set(catalog.tools) | set(META_TOOLS)
    picked: list[str] = []

    def add(names: tuple[str, ...] | list[str]) -> None:
        for n in names:
            if n in have and n not in picked:
                picked.append(n)

    add(ALWAYS_TOOLS)
    if figma_turn:
        add(CORE_TOOLS)
        for pattern, names in TOOL_GROUPS:
            if pattern.search(request):
                add(names)
        add(CORE_LATE_TOOLS)
        # Tools that the plugin's hints and skills for this request tell the model to use.
        add(_TOOL_NAME_IN_TEXT.findall(extra_text))
    if not catalog.from_plugin and figma_turn:
        add(sorted(catalog.tools))  # the built-in fallback list is small: offer all of it
    if read_only:
        picked = [n for n in picked if n in READ_TOOLS]
    return picked[: max_tools()]


def schemas_for(names: list[str], catalog: FigmaCatalog) -> list[dict[str, Any]]:
    meta = _meta_schemas()
    out = []
    for n in names:
        spec = meta.get(n) or catalog.tools.get(n)
        if spec:
            out.append(_schema(n, spec))
    return out


def plugin_hints(request: str) -> list[str]:
    """The plugin's own guidance for this request, trimmed to ``hints_max_chars()``."""
    if not request.strip() or load_catalog() is None:
        return []
    key = request.strip()[:2000]
    if key not in _hints_memo:
        payload = run_bridge("hints", {"brief": key}, timeout=30)
        blocks = payload.get("blocks") if payload.get("success") else None
        _hints_memo[key] = [str(b) for b in blocks if str(b).strip()] if isinstance(blocks, list) else []
        if len(_hints_memo) > 32:
            _hints_memo.pop(next(iter(_hints_memo)))
    return trim_hints(_hints_memo[key], hints_max_chars())


def trim_hints(blocks: list[str], cap: int) -> list[str]:
    """Keep the first rule and the most specific blocks (the plugin adds those last), in order."""
    if sum(len(b) for b in blocks) <= cap:
        return list(blocks)
    keep: set[int] = set()
    used = 0
    for i in [0, *range(len(blocks) - 1, 0, -1)]:
        if i < len(blocks) and used + len(blocks[i]) <= cap:
            keep.add(i)
            used += len(blocks[i])
    return [b for i, b in enumerate(blocks) if i in keep]


def plugin_skills_dir() -> Path | None:
    """The plugin's own skills (``<root>/skills/<name>/SKILL.md``) while its tools are on."""
    if not figma_tools_enabled():
        return None
    root = figma_root()
    if root is None:
        return None
    skills = root / "skills"
    return skills if skills.is_dir() else None


def tool_info(name: str = "") -> dict[str, Any]:
    cat = load_catalog()
    if cat is None:
        return {"success": False, "error": "Figma plugin tools are off (MAGENT_FIGMA_ROOT)."}
    name = name.strip()
    if not name:
        lines = [f"- {n}: {(cat.tools[n]['description'] or '').split('. ')[0][:110]}" for n in cat.names()]
        return {
            "success": True,
            "count": len(lines),
            "output": "Figma plugin tools (call with figma_call name=… args={…}):\n" + "\n".join(lines),
        }
    if name not in cat.tools:
        close = [n for n in cat.names() if name.replace("figma_", "") in n][:8]
        return {"success": False, "error": f"No Figma tool {name!r}." + (f" Close: {', '.join(close)}" if close else "")}
    spec = cat.tools[name]
    return {
        "success": True,
        "name": name,
        "description": spec["description"],
        "parameters": spec["parameters"],
    }


def reset_for_tests() -> None:
    global _memo
    with _lock:
        _memo = None
    _hints_memo.clear()
