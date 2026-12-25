from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from magent import config
from magent.config import PermissionMode
from magent.core.fix_plan import FixIssue, FixPlanState
from magent.core.tool_registry import ToolContext, execute_tool, openai_tool_schemas
from magent.core.turn_completion import TurnTrustReport
from magent.core.turn_gates import WebSmokeGateCounters, run_web_smoke_gate
from magent.security.backups import BackupStore
from magent.tools.inline_scripts import file_url_turn_suffix, mask_js

PAGE = '<!DOCTYPE html>\n<html><head><title>t</title></head><body>\n{}\n</body></html>\n'
ENTRY = PAGE.format('<script type="module" crossorigin src="./main.js"></script>')
ASK = "file:///E:/x/index.html I dont see the simulation. Fix it."


class InlineScriptsTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name).resolve()

    def put(self, **files: str) -> None:
        for name, text in files.items():
            (self.ws / name.replace("_", ".")).write_text(text, encoding="utf-8", newline="")

    def run_tool(self) -> dict:
        ctx = ToolContext(self.ws, PermissionMode.EDIT, BackupStore(self.ws))
        return execute_tool("inline_scripts", '{"path": "index.html"}', ctx)

    def page(self) -> str:
        return (self.ws / "index.html").read_text(encoding="utf-8")

    def test_merges_modules_without_name_clashes(self) -> None:
        self.put(
            index_html=ENTRY,
            main_js=(
                "import * as THREE from 'three';\n"
                "import size, { draw as paint, helper } from './lib.js';\n"
                "const local = 1;\nconst s = '</script>';\nconsole.log(THREE, size, paint, helper, local, s);\n"
            ),
            lib_js=(
                "// import x from './comment.js'\nconst local = 2;\n"
                "const glsl = `\nexport const fake = ${`nested ${local}`};\n`;\n"
                "export function draw() { return /[\"'`/]/.test(glsl); }\n"
                "export const helper = 3;\nexport default local;\n"
            ),
        )
        result = self.run_tool()
        self.assertTrue(result["success"], result)
        self.assertEqual(result["inlined"], ["main.js", "lib.js"])
        html = self.page()
        self.assertIn('<script type="module">', html)
        self.assertIn("import * as THREE from 'three';", html)
        self.assertIn("draw: paint, helper } = __module_1;", html)
        self.assertIn("export const fake", html)  # text inside a template is untouched
        self.assertEqual(html.count("</script>"), 1)
        self.assertTrue((self.ws / "main.js").is_file())

    def test_refuses_instead_of_guessing(self) -> None:
        for lib, reason in {
            "export let n = 0;": "changeable",
            "export * from './main.js';": "does not export|support",
            "export const other = 1;": "does not export",
            "import './main.js'; export const n = 1;": "circular|does not export",
            "export const n = import.meta.url;": "import.meta",
        }.items():
            with self.subTest(lib):
                self.put(index_html=ENTRY, main_js="import { n } from './lib.js';\n", lib_js=lib)
                result = self.run_tool()
                self.assertFalse(result["success"])
                self.assertRegex(result["error"], reason)
                self.assertEqual(self.page(), ENTRY)

    def test_mask_keeps_length(self) -> None:
        src = "a = b / c; r = /'/g; // it's\nx = `a${ {b:'}'}.b }c`;"
        self.assertEqual(len(mask_js(src)), len(src))
        self.assertTrue(mask_js(src).endswith("`;"))

    def test_guidance_only_for_blocked_file_pages(self) -> None:
        self.put(index_html=ENTRY, main_js="let a = 1;\n")
        self.assertIn('inline_scripts(path="index.html")', file_url_turn_suffix(self.ws, ASK))
        self.assertEqual(file_url_turn_suffix(self.ws, "fix the page"), "")
        names = {s["function"]["name"] for s in openai_tool_schemas(workspace=self.ws)}
        self.assertIn("inline_scripts", names)
        self.run_tool()
        self.assertEqual(file_url_turn_suffix(self.ws, ASK), "")

    def test_pasted_cors_console_error_counts_as_file_url(self) -> None:
        self.put(index_html=ENTRY, main_js="let a = 1;\n")
        ask = (
            "The page is still black and the console shows Cross-Origin Request Blocked: "
            "The Same Origin Policy disallows reading the remote resource at app.js"
        )
        self.assertIn('inline_scripts(path="index.html")', file_url_turn_suffix(self.ws, ask))

    def test_turn_cannot_finish_while_page_is_blocked(self) -> None:
        self.put(index_html=ENTRY, main_js="let a = 1;\n")

        def gate():
            return run_web_smoke_gate(
                workspace=self.ws, touched_paths={"main.js"}, user_text=ASK, client=None,
                model_id="m", permission=PermissionMode.EDIT, counters=WebSmokeGateCounters(),
                turn_trust=TurnTrustReport(), ui=mock.Mock(),
            )

        with mock.patch.object(config, "BUILTIN_WEB_SMOKE_ENABLED", False):
            self.assertEqual(gate().action, "retry")
            self.run_tool()
            self.assertEqual(gate().action, "proceed")

    def test_long_insertion_is_not_thrown_away(self) -> None:
        self.put(app_js="start();\n")
        added = "start();\n" + "".join(f"const v{i} = {i};\n" for i in range(500))
        ctx = ToolContext(self.ws, PermissionMode.EDIT, BackupStore(self.ws))
        args = {"path": "app.js", "old_string": "start();\n", "new_string": added}
        self.assertTrue(execute_tool("edit_file", json.dumps(args), ctx)["success"])

    def test_fix_plan_text_is_readable(self) -> None:
        text = str(FixPlanState([FixIssue("1", "index.html", "", "Script blocked", "inline")]))
        self.assertEqual(text, "Fix plan: ○ index.html — Script blocked")


if __name__ == "__main__":
    unittest.main()
