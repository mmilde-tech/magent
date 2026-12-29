"""Figma routing: plugin tools per request, Figma without the plugin, and building your own bridge."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from magent import config
from magent.core import figma_catalog
from magent.core.figma_catalog import load_catalog, tool_names_for_request, trim_hints
from magent.core.figma_turn import BRIDGE_SKILL, plan_figma_turn
from magent.core.intent_signals import (
    user_figma_bridge_build_turn,
    user_figma_turn,
    user_own_figma_bridge_turn,
)

PLUGIN_TOOLS = [
    "figma_preflight", "figma_context", "figma_connect", "figma_work_intent", "figma_render", "figma_set",
    "figma_find", "figma_screenshot", "figma_lint", "figma_recipe", "figma_build", "figma_create",
    "figma_eval", "figma_canvas", "figma_ds_setup", "figma_tokens", "figma_variable", "figma_logo",
    "figma_logo_design_craft", "figma_critique", "figma_glass",
]


def _describe_payload(names: list[str] = PLUGIN_TOOLS) -> dict:
    many = {f"arg{i}": {"type": "string"} for i in range(20)}
    return {
        "success": True,
        "version": "9.9.9",
        "tools": [
            {
                "name": n,
                "description": f"FORBIDDEN: no manual tutorials.\n{n} does things.",
                "parameters": {"type": "object", "properties": dict(many) if n == "figma_render" else {"a": {}},
                               **({"required": ["arg15"]} if n == "figma_render" else {})},
            }
            for n in names
        ],
    }


class IntentTests(unittest.TestCase):
    def test_bridge_build_requests(self) -> None:
        for text in (
            "create a simple CLI bridge between mAgent and Figma",
            "Write a Figma plugin that talks to a local server",
            "build me a small node script to export figma variables",
            "make a websocket server for Figma",
        ):
            self.assertTrue(user_figma_bridge_build_turn(text), text)

    def test_design_work_is_not_a_bridge_build(self) -> None:
        for text in (
            "Use the same figma file, create new page and create a full shadcn design system",
            "create a poster in Figma using the plugin",
            "make a dashboard screen in figma with the opencode-figma plugin",
            "create a CLI bridge for my database",  # no Figma
        ):
            self.assertFalse(user_figma_bridge_build_turn(text), text)

    def test_own_bridge_use(self) -> None:
        self.assertTrue(user_own_figma_bridge_turn("use my bridge to add a page in Figma"))
        self.assertFalse(user_own_figma_bridge_turn("run opencode-figma connect with the CLI in figma"))
        self.assertFalse(user_own_figma_bridge_turn("create a simple CLI bridge to Figma"))
        self.assertTrue(user_figma_turn("open the Figma file"))
        self.assertFalse(user_figma_turn("configure figma-desktop server"))


class PluginCase(unittest.TestCase):
    """A fake opencode-figma install: the bridge is patched, never Node."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "plugin"
        (self.root / "src").mkdir(parents=True)
        (self.root / "src" / "index.js").write_text("export {}", encoding="utf-8")
        skill = self.root / "skills" / "figma-logo-design"
        skill.mkdir(parents=True)
        skill.joinpath("SKILL.md").write_text(
            "---\nname: figma-logo-design\ndescription: Professional logo and wordmark marks.\n---\n"
            "Use figma_logo_design_craft for marks.\n",
            encoding="utf-8",
        )
        self.ws = self.tmp / "ws"
        self.ws.mkdir()
        self.calls: list[str] = []
        self.payload = _describe_payload()

        def fake_bridge(command: str, args=None, *, timeout: int = 60) -> dict:
            self.calls.append(command)
            if command == "describe":
                return self.payload
            if command == "hints":
                return {"success": True, "blocks": ["HARD RULE use tools", "LOGO: call figma_logo_design_craft"]}
            return {"success": False, "error": "unexpected"}

        for target, value in (
            ("magent.core.figma_catalog.figma_tools_enabled", lambda: True),
            ("magent.core.figma_catalog.figma_root", lambda: self.root),
            ("magent.core.figma_catalog.run_bridge", fake_bridge),
        ):
            p = mock.patch(target, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(config, "AGENT_STATE_DIR", self.tmp / "state")
        p.start()
        self.addCleanup(p.stop)
        figma_catalog.reset_for_tests()
        self.addCleanup(figma_catalog.reset_for_tests)


class CatalogTests(PluginCase):
    def test_reads_plugin_tools_and_caches_them(self) -> None:
        cat = load_catalog()
        self.assertTrue(cat.from_plugin)
        self.assertEqual(len(cat.tools), len(PLUGIN_TOOLS))
        figma_catalog.reset_for_tests()
        self.calls.clear()
        self.assertEqual(len(load_catalog().tools), len(PLUGIN_TOOLS))
        self.assertNotIn("describe", self.calls)  # read from the disk cache

    def test_falls_back_to_builtin_list(self) -> None:
        self.payload = {"success": False, "error": "isDaemonRunning is not defined"}
        cat = load_catalog()
        self.assertFalse(cat.from_plugin)
        self.assertIn("figma_render", cat.tools)
        self.assertIn("isDaemonRunning", cat.error)

    def test_selection_by_request(self) -> None:
        cat = load_catalog()
        plain = tool_names_for_request(cat, "fix the navbar", figma_turn=False)
        self.assertEqual(plain, ["figma_preflight", "figma_context", "figma_tool_info", "figma_call"])
        ds = tool_names_for_request(cat, "shadcn design system with dark theme in figma", figma_turn=True)
        self.assertIn("figma_ds_setup", ds)
        self.assertNotIn("figma_logo", ds)
        logo = tool_names_for_request(cat, "a logo in figma", figma_turn=True, extra_text="use figma_glass")
        self.assertIn("figma_logo", logo)
        self.assertIn("figma_glass", logo)  # named by the hints
        with mock.patch.dict(os.environ, {"MAGENT_FIGMA_MAX_TOOLS": "6"}):
            self.assertEqual(len(tool_names_for_request(cat, "logo in figma", figma_turn=True)), 6)
        ro = tool_names_for_request(cat, "review the figma design", figma_turn=True, read_only=True)
        self.assertNotIn("figma_call", ro)
        self.assertNotIn("figma_render", ro)
        self.assertIn("figma_screenshot", ro)

    def test_offered_schema_is_trimmed(self) -> None:
        cat = load_catalog()
        (render,) = figma_catalog.schemas_for(["figma_render"], cat)
        fn = render["function"]
        self.assertFalse(fn["description"].startswith("FORBIDDEN"))
        props = fn["parameters"]["properties"]
        self.assertEqual(len(props), figma_catalog.MAX_OFFERED_ARGS)
        self.assertIn("arg15", props)  # required arguments always stay
        self.assertTrue(fn["parameters"]["additionalProperties"])

    def test_trim_hints_keeps_first_and_specific(self) -> None:
        blocks = ["A" * 10, "B" * 50, "C" * 50, "D" * 20]
        self.assertEqual(trim_hints(blocks, 1000), blocks)
        self.assertEqual(trim_hints(blocks, 85), ["A" * 10, "C" * 50, "D" * 20])


class PlanTests(PluginCase):
    def test_plugin_turn(self) -> None:
        plan = plan_figma_turn(self.ws, "Create a logo for a coffee brand in Figma")
        self.assertEqual(plan.kind, "plugin")
        names = [s["function"]["name"] for s in plan.schemas]
        self.assertIn("figma_logo_design_craft", names)
        self.assertIn("figma_call", names)
        self.assertIn("LOGO: call figma_logo_design_craft", plan.suffix)
        self.assertEqual(plan.skill_names, ["figma-logo-design"])
        self.assertIn("figma-logo-design", plan.suffix)

    def test_follow_up_without_the_word_figma(self) -> None:
        self.assertEqual(plan_figma_turn(self.ws, "make the title bigger").kind, "none")
        self.assertEqual(plan_figma_turn(self.ws, "make the title bigger", recent_figma=True).kind, "plugin")

    def test_bridge_build_skips_the_plugin(self) -> None:
        plan = plan_figma_turn(self.ws, "create a simple CLI bridge between mAgent and Figma")
        self.assertEqual(plan.kind, "bridge_build")
        self.assertEqual(plan.schemas, [])
        self.assertTrue(plan.skip_plugin_skills and plan.skips_connected_app_rule)
        self.assertIn("Do not use figma_* tools", plan.suffix)
        self.assertIn("manifest.json", plan.suffix)  # the bundled bridge skill
        self.assertEqual(plan.skill_names, [BRIDGE_SKILL])
        self.assertNotIn("describe", self.calls)

    def test_own_bridge_skips_the_plugin(self) -> None:
        plan = plan_figma_turn(self.ws, "use my bridge to add a page in figma")
        self.assertEqual((plan.kind, plan.schemas), ("own_bridge", []))
        self.assertIn("run_terminal", plan.suffix)


class NoPluginTests(unittest.TestCase):
    def setUp(self) -> None:
        p = mock.patch.dict(os.environ, {"MAGENT_FIGMA_TOOLS": "0"})  # off for every caller
        p.start()
        self.addCleanup(p.stop)
        figma_catalog.reset_for_tests()
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name)

    def test_figma_request_without_plugin_explains_options(self) -> None:
        with mock.patch("magent.core.mcp_hub.connected_app_servers", return_value=[]):
            plan = plan_figma_turn(self.ws, "create a new page in figma")
        self.assertEqual((plan.kind, plan.schemas), ("no_plugin", []))
        self.assertIn("set up an MCP connection to Figma", plan.suffix)
        self.assertIn("build a small Figma bridge", plan.suffix)

    def test_with_mcp_server_uses_it(self) -> None:
        with mock.patch("magent.core.mcp_hub.connected_app_servers", return_value=[object()]):
            plan = plan_figma_turn(self.ws, "read the figma file")
        self.assertIn("connected Figma MCP server", plan.suffix)

    def test_bridge_build_still_works(self) -> None:
        plan = plan_figma_turn(self.ws, "create a simple CLI bridge between mAgent and Figma")
        self.assertEqual(plan.kind, "bridge_build")
        self.assertIn("manifest.json", plan.suffix)

    def test_no_figma_tools_in_schemas(self) -> None:
        from magent.core.tool_registry import openai_tool_schemas

        names = [s["function"]["name"] for s in openai_tool_schemas(workspace=self.ws)]
        self.assertFalse([n for n in names if n.startswith("figma_")])

    def test_plugin_only_skill_is_not_selected(self) -> None:
        from magent.core.skills import ensure_skills_dirs, select_skills

        with mock.patch.object(config, "STATE_DIR", self.ws / "state"):
            ensure_skills_dirs(self.ws)
            picked = [e.name for e in select_skills(self.ws, "create a page in figma")]
        self.assertNotIn("figma-desktop", picked)


class DispatchTests(PluginCase):
    def test_meta_tools(self) -> None:
        from magent.tools.figma_tools import figma_used_recently, tool_figma_dispatch

        listing = tool_figma_dispatch("figma_tool_info", {})
        self.assertTrue(listing["success"])
        self.assertIn("figma_logo", listing["output"])
        one = tool_figma_dispatch("figma_tool_info", {"name": "figma_render"})
        self.assertEqual(len(one["parameters"]["properties"]), 20)  # the full guide, untrimmed
        seen: list[tuple[str, dict]] = []
        with mock.patch(
            "magent.tools.figma_tools.invoke_figma_tool",
            lambda n, a: seen.append((n, a)) or {"success": True, "output": "ok"},
        ):
            out = tool_figma_dispatch("figma_call", {"name": "figma_logo", "args": '{"brief": "x"}'}, self.ws)
            self.assertTrue(out["success"])
            self.assertEqual(seen, [("figma_logo", {"brief": "x"})])
            self.assertTrue(figma_used_recently(self.ws))
            bad = tool_figma_dispatch("figma_nope", {}, self.ws)
            self.assertIn("figma_tool_info", bad["error"])
            loop = tool_figma_dispatch("figma_call", {"name": "figma_call"}, self.ws)
            self.assertFalse(loop["success"])


if __name__ == "__main__":
    unittest.main()
