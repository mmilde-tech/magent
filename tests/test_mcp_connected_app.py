"""Edit turns that name a connected app: change the app with its tools, never a workspace stand-in."""

from __future__ import annotations

import json
from unittest import mock

from magent.core import mcp_hub
from magent.core.mcp_config import user_config_path
from magent.core.mcp_hub import (
    connected_app_servers,
    connected_app_turn_suffix,
    known_server_note,
    mcp_prompt_block,
)
from tests.test_mcp_hub import McpTestCase

FIGMA_DESKTOP = {"url": "http://127.0.0.1:3845/mcp", "type": "http"}


class ConnectedAppTests(McpTestCase):
    def write_user(self, servers: dict) -> None:
        path = user_config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")

    def test_request_naming_the_app_matches_its_server(self) -> None:
        self.write_user({"figma-desktop": FIGMA_DESKTOP, "linear": {"url": "https://mcp.linear.app/mcp"}})
        names = lambda t: [s.label for s in connected_app_servers(self.ws, t)]  # noqa: E731
        self.assertEqual(names("Use the same figma file, create new page with a design system"), ["figma-desktop"])
        self.assertEqual(names("Fix the login bug in app.py"), [])
        # "desktop" alone is a generic word, not the app.
        self.assertEqual(names("Make the desktop layout wider"), [])
        self.assertEqual(names("close the Linear issue about login"), ["linear"])

    def test_suffix_forbids_workspace_stand_in(self) -> None:
        self.write_user({"figma-desktop": FIGMA_DESKTOP})
        suf = connected_app_turn_suffix(self.ws, "create a new page in figma with shadcn tokens")
        self.assertIn("[Connected app]", suf)
        self.assertIn("mcp__figma_desktop__*", suf)
        self.assertIn("Do not write HTML", suf)
        self.assertIn("cannot create or change", suf)  # the desktop server's known limit

    def test_no_suffix_without_match_or_when_mcp_off(self) -> None:
        self.write_user({"figma-desktop": FIGMA_DESKTOP})
        self.assertEqual(connected_app_turn_suffix(self.ws, "fix the navbar"), "")
        with mock.patch.object(mcp_hub.config, "MCP_ENABLED", False):
            self.assertEqual(connected_app_turn_suffix(self.ws, "edit the figma file"), "")

    def test_known_server_notes(self) -> None:
        self.write_user(
            {
                "figma-desktop": FIGMA_DESKTOP,
                "figma-remote": {"url": "https://mcp.figma.com/mcp"},
                "other": {"url": "http://127.0.0.1:9000/mcp"},
            }
        )
        servers = {s.label: s for s in connected_app_servers(self.ws, "figma other")}
        self.assertIn("desktop MCP server", known_server_note(servers["figma-desktop"]))
        self.assertIn("approved list", known_server_note(servers["figma-remote"]))
        self.assertEqual(known_server_note(servers["other"]), "")

    def test_system_prompt_rule(self) -> None:
        self.write_user({"figma-desktop": FIGMA_DESKTOP})
        self.assertIn("never write workspace files as a stand-in", mcp_prompt_block(self.ws))
