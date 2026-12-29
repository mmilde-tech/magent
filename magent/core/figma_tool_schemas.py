# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Built-in tool schemas for opencode-figma: the fallback when the plugin's own list cannot be read
(``figma_catalog`` normally takes every tool, with its real arguments, from the plugin)."""

from __future__ import annotations

from typing import Any


def _figma_fn(
    name: str,
    description: str,
    properties: dict[str, Any],
    *,
    required: list[str] | None = None,
    extra: bool = True,
) -> dict:
    params: dict[str, Any] = {
        "type": "object",
        "properties": properties,
        "required": required or [],
    }
    if extra:
        params["additionalProperties"] = True
    return {
        "type": "function",
        "function": {"name": name, "description": description, "parameters": params},
    }


_FIGMA_HINT = (
    "Local Figma Desktop (CDP). Do not give manual Figma UI tutorials — call this tool. "
    "First figma_* call auto-connects when Figma has a design file open."
)


def build_figma_tool_schemas() -> list[dict]:
    return [
        _figma_fn(
            "figma_connect",
            "Connect or refresh Figma Desktop CDP. Usually automatic on other figma_* calls. "
            + _FIGMA_HINT,
            {
                "forceRestart": {
                    "type": "boolean",
                    "description": "Quit and restart Figma if CDP is wedged.",
                }
            },
            required=[],
        ),
        _figma_fn(
            "figma_preflight",
            "Health check: CDP, design tab, daemon, selection before complex work.",
            {},
            required=[],
        ),
        _figma_fn(
            "figma_context",
            "Snapshot: CDP port, page, selection, component count.",
            {},
            required=[],
        ),
        _figma_fn(
            "figma_settings",
            "Get/set strict targeting (require explicit nodeId vs use selection).",
            {
                "action": {"type": "string", "description": "get | set"},
                "strict": {"type": "boolean"},
            },
        ),
        _figma_fn(
            "figma_create",
            "Create primitive nodes (frame, text, rect). Reusable UI → figma_build/figma_recipe.",
            {
                "type": {"type": "string"},
                "name": {"type": "string"},
                "content": {"type": "string"},
                "width": {"type": "number"},
                "height": {"type": "number"},
                "fill": {"type": "string"},
                "stroke": {"type": "string"},
                "rounded": {"type": "number"},
                "action": {"type": "string", "description": "to-component"},
                "nodeId": {"type": "string"},
            },
        ),
        _figma_fn(
            "figma_set",
            "Set node property (fill, stroke, gap, radius, opacity, fontSize, etc.).",
            {
                "property": {"type": "string"},
                "value": {"type": "string"},
                "nodeId": {"type": "string"},
            },
            required=["property", "value"],
        ),
        _figma_fn(
            "figma_render",
            "Render JSX layout into Figma (Frame, HStack, Text, Instance, var: tokens).",
            {"jsx": {"type": "string"}},
            required=["jsx"],
        ),
        _figma_fn(
            "figma_build",
            "Deterministic component set: button, input, card, badge, hero, notification, etc.",
            {"kind": {"type": "string"}, "preset": {"type": "string"}},
            required=["kind"],
        ),
        _figma_fn(
            "figma_recipe",
            "Idempotent recipe rebuild (button, input, card, token-apply, …).",
            {"recipe": {"type": "string"}, "action": {"type": "string"}},
            required=["recipe"],
        ),
        _figma_fn(
            "figma_component",
            "Component sets: create-set, instances, rebuild. Prefer over duplicating frames.",
            {"action": {"type": "string"}, "name": {"type": "string"}},
        ),
        _figma_fn(
            "figma_tokens",
            "Design tokens preset shadcn | tailwind | ds, or action visualize.",
            {"preset": {"type": "string"}, "action": {"type": "string"}},
        ),
        _figma_fn(
            "figma_export",
            "Export node to file. format: png | jpg | svg | pdf.",
            {"format": {"type": "string"}, "nodeId": {"type": "string"}, "scale": {"type": "number"}},
            required=["format"],
        ),
        _figma_fn(
            "figma_screenshot",
            "PNG screenshot @2x of node or selection.",
            {"nodeId": {"type": "string"}, "output": {"type": "string"}},
        ),
        _figma_fn(
            "figma_analyze",
            "Analyze colors | typography | spacing | canvas.",
            {"type": {"type": "string"}, "nodeId": {"type": "string"}},
            required=["type"],
        ),
        _figma_fn(
            "figma_lint",
            "Accessibility lint (contrast, touch targets, names).",
            {"rule": {"type": "string"}, "nodeId": {"type": "string"}},
        ),
        _figma_fn(
            "figma_find",
            "Find nodes by name pattern (* wildcard).",
            {"pattern": {"type": "string"}, "type": {"type": "string"}},
            required=["pattern"],
        ),
        _figma_fn(
            "figma_variable",
            "Variables: list | create | delete-all | visualize.",
            {"action": {"type": "string"}, "name": {"type": "string"}, "collection": {"type": "string"}},
            required=["action"],
        ),
        _figma_fn(
            "figma_collection",
            "Variable collections: list | create.",
            {"action": {"type": "string"}, "name": {"type": "string"}},
            required=["action"],
        ),
        _figma_fn(
            "figma_canvas",
            "Canvas: info | list | arrange | zoom-fit | clear.",
            {"action": {"type": "string"}},
            required=["action"],
        ),
        _figma_fn(
            "figma_eval",
            "Run Figma plugin API code (figma.*).",
            {"code": {"type": "string"}},
            required=["code"],
        ),
        _figma_fn(
            "figma_daemon",
            "Optional speed daemon: start | stop | restart | status.",
            {"action": {"type": "string"}},
            required=["action"],
        ),
        _figma_fn(
            "figma_validate",
            "Validate component set structure by name.",
            {
                "type": {"type": "string", "description": "component-set"},
                "name": {"type": "string"},
            },
            required=["name"],
        ),
        _figma_fn(
            "figma_textstyle",
            "Text styles: list | create.",
            {"action": {"type": "string"}},
            required=["action"],
        ),
        _figma_fn(
            "figma_effect",
            "Effect styles: list | create.",
            {"action": {"type": "string"}},
            required=["action"],
        ),
        _figma_fn(
            "figma_layout",
            "Set child layout sizing FILL | HUG | FIXED in auto-layout.",
            {
                "horizontal": {"type": "string"},
                "vertical": {"type": "string"},
                "nodeId": {"type": "string"},
            },
        ),
    ]


FIGMA_TOOL_SCHEMAS: list[dict] = build_figma_tool_schemas()

FIGMA_TOOL_NAMES: frozenset[str] = frozenset(
    s["function"]["name"] for s in FIGMA_TOOL_SCHEMAS
)