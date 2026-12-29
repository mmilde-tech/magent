# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Per-turn Figma routing: which Figma tools to offer and what to tell the model.

- ``plugin``: opencode-figma is set up — its tools, its hints and one fitting skill of its own.
- ``no_plugin``: the request is about Figma but mAgent has no way to write there (an MCP server may
  read). Say so and how to get it; never a workspace stand-in.
- ``bridge_build``: the user wants their own Figma integration (CLI, bridge, plugin) built as code.
  A coding task: no Figma tools, the bridge-build skill.
- ``own_bridge``: Figma work through a bridge the user built — use it, not the plugin.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from magent.core.figma_catalog import (
    load_catalog,
    plugin_hints,
    plugin_skills_dir,
    schemas_for,
    tool_names_for_request,
)
from magent.core.intent_signals import (
    user_figma_bridge_build_turn,
    user_figma_turn,
    user_message_part,
    user_own_figma_bridge_turn,
)

FIGMA_TAG = "[Figma]"
BRIDGE_SKILL = "figma-bridge-build"
PLUGIN_SKILL_MAX_CHARS = 3000


@dataclass
class FigmaTurnPlan:
    kind: str = "none"  # none | plugin | no_plugin | bridge_build | own_bridge
    schemas: list[dict[str, Any]] | None = None  # None: the default (always-on few)
    suffix: str = ""
    # Skills that drive the plugin's tools do not belong in this turn.
    skip_plugin_skills: bool = False
    skill_names: list[str] = field(default_factory=list)

    @property
    def skips_connected_app_rule(self) -> bool:
        return self.kind in ("bridge_build", "own_bridge")


def figma_tool_schemas(
    request: str, *, figma_turn: bool, read_only: bool = False, extra_text: str = ""
) -> list[dict[str, Any]]:
    catalog = load_catalog()
    if catalog is None:
        return []
    names = tool_names_for_request(
        catalog, request, figma_turn=figma_turn, read_only=read_only, extra_text=extra_text
    )
    return schemas_for(names, catalog)


_STOP = frozenset(
    "about after before being their there these those which while would should could figma design designs "
    "designer professional create creates using load loads when user users asks brief prompt style styles "
    "complex simple other plugin opencode-figma native only generic work".split()
)


def _skill_words(name: str, description: str) -> set[str]:
    words = re.findall(r"[a-z][a-z-]{3,}", f"{name.replace('-', ' ')} {description}".lower())
    return {w.rstrip("s") for w in words if w not in _STOP and len(w) >= 4}


def pick_plugin_skill(request: str) -> tuple[str, str] | None:
    """(name, body) of the plugin skill that best fits the request, if any fits clearly."""
    from magent.core.skills import _FRONT_MATTER, _parse_skill_meta

    base = plugin_skills_dir()
    if base is None or not request.strip():
        return None
    asked = {w.rstrip("s") for w in re.findall(r"[a-z][a-z-]{3,}", request.lower())}
    best: tuple[int, str, str] | None = None
    for skill in sorted(base.glob("*/SKILL.md")):
        try:
            text = skill.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        name, desc = _parse_skill_meta(text)
        name = name or skill.parent.name
        name_hits = len(asked & _skill_words(name, ""))
        score = len(asked & _skill_words(name, desc)) + name_hits
        if not name_hits and ("opt-in" in desc.lower() or score < 4):
            continue  # the request must name the skill's subject (specialty skills always)
        if score >= 2 and (best is None or score > best[0]):
            body = _FRONT_MATTER.sub("", text, count=1).strip()
            best = (score, name, body)
    if best is None:
        return None
    _score, name, body = best
    if len(body) > PLUGIN_SKILL_MAX_CHARS:
        body = body[:PLUGIN_SKILL_MAX_CHARS] + f"\n… (truncated — load_skill {name} for the rest)"
    return name, body


def plugin_skill_names() -> list[str]:
    base = plugin_skills_dir()
    return sorted(p.parent.name for p in base.glob("*/SKILL.md")) if base else []


def _plugin_suffix(request: str, hints: list[str], skill: tuple[str, str] | None) -> str:
    lines = [
        f"\n\n---\n{FIGMA_TAG} Work in the open Figma file with the figma_* tools (opencode-figma).",
        "- Your tool list holds the Figma tools for this request. figma_call runs any other plugin tool; "
        "figma_tool_info lists them all or shows one tool's full guide.",
        "- Changes happen in Figma: do not write HTML/CSS or other workspace files for this unless asked.",
        "- If a figma_* call fails with a connection or setup error, report it — do not debug the plugin's code.",
    ]
    if hints:
        lines.append("\nPlugin guidance for this request:\n" + "\n".join(hints))
    if skill:
        lines.append(f"\n[Figma skill: {skill[0]}]\n{skill[1]}")
    others = [n for n in plugin_skill_names() if not skill or n != skill[0]]
    if others:
        lines.append("\nOther Figma skills (load_skill <name> when the brief fits): " + ", ".join(others))
    return "\n".join(lines) + "\n"


def _no_plugin_suffix(has_figma_server: bool) -> str:
    lines = [
        f"\n\n---\n{FIGMA_TAG} mAgent's Figma plugin tools (figma_*, opencode-figma) are not set up.",
    ]
    if has_figma_server:
        lines.append(
            "- Use the connected Figma MCP server's tools (mcp__…) for what they can do. If the request needs a "
            "change they cannot make, say so — do not build workspace files as a stand-in."
        )
    else:
        lines.append(
            "- No Figma connection is configured. If the request needs Figma itself, tell the user how to "
            "connect: Figma's desktop MCP server (in Figma Desktop's Dev Mode, enable the desktop MCP server, "
            "then ask mAgent to \"set up an MCP connection to Figma\"; it can read designs), or opencode-figma "
            "for writing (MAGENT_FIGMA_ROOT)."
        )
    lines.append(
        "- Ways to write to the canvas without opencode-figma: a Figma MCP server that has write tools, or "
        "ask mAgent to build a small Figma bridge (a development plugin plus a local CLI) in a workspace."
    )
    lines.append(
        "- Code for this workspace from a Figma design (screenshots, exported values, MCP design context) is a "
        "normal file task."
    )
    return "\n".join(lines) + "\n"


def _bridge_skill_body(workspace: Path) -> str:
    """The user's own copy of the skill if they changed it, else the one shipped with mAgent."""
    from magent.core.skills import _FRONT_MATTER, _starter_skills_dir, load_skill_body

    bundled = _starter_skills_dir() / BRIDGE_SKILL / "SKILL.md"
    body, _err = load_skill_body(workspace, BRIDGE_SKILL)
    if body:
        return body
    try:
        return _FRONT_MATTER.sub("", bundled.read_text(encoding="utf-8"), count=1).strip()
    except OSError:
        return ""


def _bridge_build_suffix(workspace: Path) -> str:
    body = _bridge_skill_body(workspace)
    head = (
        f"\n\n---\n{FIGMA_TAG} The user wants their own Figma bridge built as code in this workspace.\n"
        "- This is a coding task: write the files with the file tools and run them with run_terminal.\n"
        "- Do not use figma_* tools, mcp__ Figma tools or the opencode-figma plugin for it, and do not copy "
        "their code.\n"
    )
    return head + ("\n" + body + "\n" if body else "")


def _own_bridge_suffix() -> str:
    return (
        f"\n\n---\n{FIGMA_TAG} Use the Figma bridge the user built in this workspace (find its CLI, read its "
        "README or usage, run it with run_terminal). Do not switch to figma_* tools or opencode-figma. If the "
        "bridge reports that the Figma plugin is not connected, tell the user to run it in Figma "
        "(Plugins → Development).\n"
    )


def plan_figma_turn(
    workspace: Path,
    user_text: str,
    *,
    read_only: bool = False,
    recent_figma: bool = False,
) -> FigmaTurnPlan:
    """Never raises: a broken plugin install falls back to the default tools."""
    text = user_message_part(user_text or "")
    try:
        if user_figma_bridge_build_turn(text):
            return FigmaTurnPlan(
                kind="bridge_build",
                schemas=[],
                suffix=_bridge_build_suffix(workspace),
                skip_plugin_skills=True,
                skill_names=[BRIDGE_SKILL],
            )
        if user_own_figma_bridge_turn(text):
            return FigmaTurnPlan(kind="own_bridge", schemas=[], suffix=_own_bridge_suffix(), skip_plugin_skills=True)
        named = user_figma_turn(text)
        if load_catalog() is not None:
            if not (named or recent_figma):
                return FigmaTurnPlan()
            hints = [] if read_only else plugin_hints(text)
            skill = None if read_only else pick_plugin_skill(text)
            extra = "\n".join(hints) + ("\n" + skill[1] if skill else "")
            schemas = figma_tool_schemas(text, figma_turn=True, read_only=read_only, extra_text=extra)
            return FigmaTurnPlan(
                kind="plugin",
                schemas=schemas,
                suffix="" if read_only else _plugin_suffix(text, hints, skill),
                skill_names=[skill[0]] if skill else [],
            )
        if named and not read_only:
            from magent.core.mcp_hub import connected_app_servers

            has_server = bool(connected_app_servers(workspace, "figma"))
            return FigmaTurnPlan(kind="no_plugin", schemas=[], suffix=_no_plugin_suffix(has_server))
    except Exception:
        return FigmaTurnPlan()
    return FigmaTurnPlan()
