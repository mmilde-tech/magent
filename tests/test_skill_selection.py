from __future__ import annotations

import ast
import re
import tempfile
import unittest
from pathlib import Path

from config import PermissionMode
from core.harness_user_suffix import strip_harness_user_suffixes
from core.skills import ensure_skills_dirs, select_skills, skills_turn_suffix
from core.tool_registry import openai_tool_schemas

_ROOT = Path(__file__).resolve().parent.parent


class SkillSelectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        ensure_skills_dirs(self.ws)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def names(self, text: str) -> list[str]:
        return [e.name for e in select_skills(self.ws, text)]

    def test_request_picks_fitting_skills(self) -> None:
        self.assertEqual(
            set(self.names("when a bezier curve is resized it loses the overlay position")),
            {"canvas-svg-interaction", "debug-a-bug"},
        )
        self.assertEqual(self.names("the login shows an error"), ["debug-a-bug"])
        self.assertEqual(self.names("add a test for the parser"), ["write-a-test"])
        self.assertIn("web-design-baseline", self.names("create a landing page for a bakery"))
        for text in ("hello", "rename the title to Home", "explain main.py", "make the fixed header blue"):
            self.assertEqual(self.names(text), [], text)

    def test_package_skills_need_the_package(self) -> None:
        text = "the react component renders twice"
        self.assertNotIn("react-vite-app", self.names(text))
        (self.ws / "package.json").write_text('{"devDependencies": {"vite": "6"}}', encoding="utf-8")
        self.assertIn("react-vite-app", self.names(text))

    def test_own_skill_by_trigger_and_by_name(self) -> None:
        folder = self.ws / ".local-agent" / "skills" / "my-invoices"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text(
            "---\nname: my-invoices\ndescription: x\ntriggers: invoice\n---\nUse net prices.\n",
            encoding="utf-8",
        )
        self.assertEqual(self.names("show invoices by month"), ["my-invoices"])
        chosen = select_skills(self.ws, "use my-invoices here")
        suffix = skills_turn_suffix(self.ws, chosen)
        self.assertIn("Use net prices.", suffix)
        # Old turns must not keep the skill text.
        self.assertEqual(strip_harness_user_suffixes("do it" + suffix), "do it")


class OfferedToolTests(unittest.TestCase):
    def test_revert_turn_gets_the_backup_tools(self) -> None:
        def names(**kw) -> set[str]:
            with tempfile.TemporaryDirectory() as td:
                schemas = openai_tool_schemas(
                    workspace=Path(td), permission=PermissionMode.EDIT, **kw
                )
            return {s["function"]["name"] for s in schemas}

        self.assertNotIn("restore_file", names())
        self.assertLessEqual({"restore_file", "list_file_backups"}, names(include_backups=True))

    def test_guidance_does_not_name_hidden_tools(self) -> None:
        hidden = re.compile(r"\b(apply_patch|replace_block|replace_lines|read_block)\b")
        own = {  # the hidden tools themselves, and lists of tool names
            "tool_registry.py", "tool_tiers.py", "filesystem.py", "patch_apply.py", "block_tools.py",
            "tool_args_required.py", "execution_loop.py",
        }  # fmt: skip
        bad = []
        for path in [*(_ROOT / "core").glob("*.py"), *(_ROOT / "tools").glob("*.py")]:
            if path.name in own:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            docs = {
                id(n.body[0].value)
                for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))
                and n.body
                and isinstance(n.body[0], ast.Expr)
            }
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
                    if " " in node.value and hidden.search(node.value):
                        bad.append(f"{path.name}:{node.lineno}: {node.value[:80]!r}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
