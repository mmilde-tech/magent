from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import config
from config import PermissionMode
from core.tool_registry import ToolContext, execute_tool, openai_tool_schemas
from tools import web_search

DDG_PAGE = """
<div class="result"><a rel="nofollow" class="result__a"
 href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fthreejs.org%2Fdocs%2F&amp;rut=x">Three.js <b>docs</b></a>
<a class="result__snippet" href="#">The <b>three.js</b> manual &amp; API.</a></div>
<div class="result"><a class="result__a" href="https://duckduckgo.com/y.js?ad=1">Ad</a></div>
<div class="result"><a class="result__a" href="https://example.org/page">Example</a>
<a class="result__snippet" href="#">Second.</a></div>
"""


def _names(**kw) -> set[str]:
    with tempfile.TemporaryDirectory() as td:
        return {s["function"]["name"] for s in openai_tool_schemas(workspace=Path(td), **kw)}


class WebSearchGatingTests(unittest.TestCase):
    def setUp(self) -> None:
        patcher = mock.patch.object(config, "WEB_SEARCH_ASK_ENABLED", True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_agent_mode_never_gets_web_tools(self) -> None:
        names = _names(ask_only=False, agent_ask_mode=False, permission=PermissionMode.FULL)
        self.assertFalse(names & {"web_search", "web_fetch"})
        # A plain question asked in Agent mode is ask_only but not ASK mode.
        names = _names(ask_only=True, agent_ask_mode=False)
        self.assertFalse(names & {"web_search", "web_fetch"})

    def test_ask_mode_gets_web_tools_only_when_switched_on(self) -> None:
        self.assertIn("web_search", _names(ask_only=True, agent_ask_mode=True))
        with mock.patch.object(config, "WEB_SEARCH_ASK_ENABLED", False):
            self.assertNotIn("web_search", _names(ask_only=True, agent_ask_mode=True))

    def test_agent_mode_schema_list_unchanged_by_switch(self) -> None:
        on = _names(ask_only=False, agent_ask_mode=False)
        with mock.patch.object(config, "WEB_SEARCH_ASK_ENABLED", False):
            off = _names(ask_only=False, agent_ask_mode=False)
        self.assertEqual(on, off)

    def _ctx(self, td: str, ask: bool) -> ToolContext:
        return ToolContext(
            workspace=Path(td), permission=PermissionMode.EDIT, ask_only=ask, agent_ask_mode=ask
        )

    def test_execution_refused_outside_ask_mode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            res = execute_tool("web_search", json.dumps({"query": "x"}), self._ctx(td, False))
        self.assertFalse(res["success"])
        self.assertIn("Ask mode", res["error"])

    def test_per_turn_limit(self) -> None:
        fake = {"success": True, "results": [], "sources": []}
        with tempfile.TemporaryDirectory() as td, mock.patch.object(
            web_search, "tool_web_search", return_value=fake
        ), mock.patch.object(config, "WEB_SEARCH_MAX_CALLS_PER_TURN", 2):
            ctx = self._ctx(td, True)
            for _ in range(2):
                self.assertTrue(execute_tool("web_search", '{"query": "q"}', ctx)["success"])
            res = execute_tool("web_search", '{"query": "q"}', ctx)
        self.assertFalse(res["success"])
        self.assertIn("limit", res["error"])


class WebSearchParsingTests(unittest.TestCase):
    def test_ddg_results_unwrap_redirect_and_skip_ads(self) -> None:
        rows = web_search.parse_ddg_html(DDG_PAGE, 5)
        self.assertEqual([r["url"] for r in rows], ["https://threejs.org/docs/", "https://example.org/page"])
        self.assertEqual(rows[0]["title"], "Three.js docs")
        self.assertEqual(rows[0]["snippet"], "The three.js manual & API.")

    def test_search_result_carries_sources(self) -> None:
        with mock.patch.object(web_search, "_search_ddg", return_value=web_search.parse_ddg_html(DDG_PAGE, 5)), \
                mock.patch.object(web_search, "search_backend", return_value="duckduckgo-html"):
            res = web_search.tool_web_search("three.js docs")
        self.assertTrue(res["success"])
        self.assertEqual(res["sources"][0], {"url": "https://threejs.org/docs/", "title": "Three.js docs"})

    def test_bot_check_reports_setup_instead_of_empty_results(self) -> None:
        with mock.patch.object(web_search, "_search_ddg", side_effect=web_search.SearchBlocked("bot check")), \
                mock.patch.object(web_search, "search_backend", return_value="duckduckgo-html"):
            res = web_search.tool_web_search("anything")
        self.assertFalse(res["success"])
        self.assertTrue(res["setup_needed"])
        self.assertIn("pip install ddgs", res["error"])

    def test_backend_order(self) -> None:
        with mock.patch.object(config, "WEB_SEARCH_SEARXNG_URL", "http://sx"):
            self.assertEqual(web_search.search_backend(), "searxng")
        with mock.patch.object(config, "WEB_SEARCH_SEARXNG_URL", ""), \
                mock.patch.object(config, "WEB_SEARCH_BRAVE_API_KEY", "k"):
            self.assertEqual(web_search.search_backend(), "brave")

    def test_html_to_text_drops_scripts_and_keeps_title(self) -> None:
        title, text = web_search.html_to_text(
            "<html><head><title>T</title><script>evil()</script></head>"
            "<body><nav>menu</nav><p>Hello</p><p>World</p></body></html>"
        )
        self.assertEqual(title, "T")
        self.assertNotIn("evil", text)
        self.assertNotIn("menu", text)
        self.assertIn("Hello", text)

    def test_fetch_refuses_local_and_private_hosts(self) -> None:
        for url in ("http://localhost:8080/", "http://127.0.0.1/", "http://192.168.1.1/admin", "file:///C:/x"):
            res = web_search.tool_web_fetch(url)
            self.assertFalse(res["success"], url)


if __name__ == "__main__":
    unittest.main()
