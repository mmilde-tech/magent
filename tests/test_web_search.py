from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from magent import config
from magent.config import PermissionMode
from magent.core.tool_registry import ToolContext, execute_tool, openai_tool_schemas
from magent.tools import web_search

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
    """Web tools follow the internet switch (security/internet.py), in Ask and Agent mode alike."""

    def setUp(self) -> None:
        from magent.security import internet

        internet.reset_override()
        patcher = mock.patch.dict("os.environ", {"MAGENT_INTERNET": "ask"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(internet.reset_override)

    def test_both_modes_get_web_tools_unless_off(self) -> None:
        for ask in (True, False):
            self.assertIn("web_search", _names(ask_only=ask, agent_ask_mode=ask, permission=PermissionMode.FULL))
        with mock.patch.dict("os.environ", {"MAGENT_INTERNET": "off"}):
            for ask in (True, False):
                names = _names(ask_only=ask, agent_ask_mode=ask, permission=PermissionMode.FULL)
                self.assertFalse(names & {"web_search", "web_fetch"})

    def _ctx(self, td: str, ask: bool) -> ToolContext:
        return ToolContext(
            workspace=Path(td), permission=PermissionMode.EDIT, ask_only=ask, agent_ask_mode=ask
        )

    def test_execution_refused_when_off(self) -> None:
        with tempfile.TemporaryDirectory() as td, mock.patch.dict("os.environ", {"MAGENT_INTERNET": "off"}):
            res = execute_tool("web_search", json.dumps({"query": "x"}), self._ctx(td, False))
        self.assertFalse(res["success"])
        self.assertIn("Internet is off", res["error"])

    def test_results_mark_turn_tainted_and_remember_urls(self) -> None:
        fake = {"success": True, "results": [], "sources": [{"url": "https://a.example/x", "title": "A"}]}
        with tempfile.TemporaryDirectory() as td, mock.patch.object(web_search, "tool_web_search", return_value=fake):
            ctx = self._ctx(td, False)
            self.assertFalse(ctx.web_tainted)
            execute_tool("web_search", '{"query": "q"}', ctx)
        self.assertTrue(ctx.web_tainted)
        self.assertIn("https://a.example/x", ctx.web_urls)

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

    def setUp(self) -> None:
        patcher = mock.patch.object(web_search.time, "sleep")
        self.sleep = patcher.start()
        self.addCleanup(patcher.stop)

    def _fake_ddgs(self, outcomes: dict):
        calls: list[str] = []

        class FakeDDGS:
            def __init__(self, **kw) -> None:
                pass

            def text(self, query, max_results, backend):
                calls.append(backend)
                out = outcomes[backend]
                if isinstance(out, list) and out and isinstance(out[0], list):
                    out = out.pop(0)  # per-call outcomes
                if isinstance(out, Exception):
                    raise out
                return out

        return FakeDDGS, calls

    def test_ddgs_falls_through_to_next_engine(self) -> None:
        row = {"title": "Q", "href": "https://huggingface.co/q", "body": "b"}
        fake, calls = self._fake_ddgs(
            {"bing": TimeoutError("timed out"), "google": [], "yahoo": [row], "brave": [row]}
        )
        with mock.patch.dict("sys.modules", {"ddgs": mock.Mock(DDGS=fake)}), \
                mock.patch.object(config, "WEB_SEARCH_DDGS_BACKENDS", "bing,google,yahoo,brave"):
            rows = web_search._search_ddgs("q", 3)
        self.assertEqual(calls, ["bing", "google", "yahoo"])
        self.assertEqual(rows[0]["url"], "https://huggingface.co/q")

    def test_ddgs_all_engines_fail_reports_each(self) -> None:
        fake, _calls = self._fake_ddgs({"bing": TimeoutError("t1"), "google": TimeoutError("t2")})
        with mock.patch.dict("sys.modules", {"ddgs": mock.Mock(DDGS=fake)}), \
                mock.patch.object(config, "WEB_SEARCH_DDGS_BACKENDS", "bing,google"):
            with self.assertRaises(RuntimeError) as ctx:
                web_search._search_ddgs("q", 3)
        self.assertIn("bing", str(ctx.exception))
        self.assertIn("google", str(ctx.exception))

    def test_ddgs_no_results_anywhere_is_empty_not_error(self) -> None:
        fake, _calls = self._fake_ddgs({"bing": [], "google": []})
        with mock.patch.dict("sys.modules", {"ddgs": mock.Mock(DDGS=fake)}), \
                mock.patch.object(config, "WEB_SEARCH_DDGS_BACKENDS", "bing,google"):
            self.assertEqual(web_search._search_ddgs("q", 3), [])

    def test_ddgs_quick_failed_pass_retries_once(self) -> None:
        row = {"title": "Q", "href": "https://example.org/q", "body": "b"}
        fake, calls = self._fake_ddgs({"google": [[], [row]], "yahoo": [[], []]})
        with mock.patch.dict("sys.modules", {"ddgs": mock.Mock(DDGS=fake)}), \
                mock.patch.object(config, "WEB_SEARCH_DDGS_BACKENDS", "google,yahoo"):
            rows = web_search._search_ddgs("q", 3)
        self.assertEqual(calls, ["google", "yahoo", "google"])
        self.assertEqual(len(rows), 1)
        self.sleep.assert_called_once()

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
