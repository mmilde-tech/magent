"""Anthropic public skills: catalog, matching, approval (once / always / no), verified download. No network."""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path, PurePosixPath
from unittest import mock

import httpx

from magent import config
from magent.core import anthropic_skills as anth
from magent.security import internet

SKILL_MD = "---\nname: demo\ndescription: Demo skill\n---\n# Demo\n\nRun scripts/do.py first.\n"
FILES = {"SKILL.md": SKILL_MD.encode(), "scripts/do.py": b"print('ok')\n", "LICENSE.txt": b"Apache License\n"}


def _catalog(files: dict[str, bytes], name: str = "demo-skill") -> dict:
    return {
        "commit": "0123456789abcdef0123",
        "url": "https://github.com/anthropics/skills",
        "raw": "https://raw.githubusercontent.com/anthropics/skills/0123456789abcdef0123/skills",
        "skills": {
            name: {
                "description": "Makes demo widgets.",
                "triggers": ["demo widget", "widgetize"],
                "replaces": ["word-document"],
                "files": [[rel, len(data), hashlib.sha256(data).hexdigest()] for rel, data in files.items()],
            }
        },
    }


class _Ui:
    def __init__(self, answer: str = "once") -> None:
        self.answer = answer
        self.asked: list[str] = []
        self.notes: list[str] = []

    def confirm_skill_use(self, reason: str) -> str:
        self.asked.append(reason)
        return self.answer

    def activity_note(self, text: str) -> None:
        self.notes.append(text)


class Case(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name) / "state"
        for name, value in {
            "STATE_DIR": self.state,
            "ANTHROPIC_SKILLS": True,
            "ANTHROPIC_SKILLS_AUTO_APPROVE": False,
        }.items():
            p = mock.patch.object(config, name, value)
            p.start()
            self.addCleanup(p.stop)
        internet.set_mode("ask", persist=False)
        self.addCleanup(internet.reset_override)
        anth.reset_session()
        self.addCleanup(anth.reset_session)
        self.served = dict(FILES)
        self.requests: list[str] = []
        self.use_catalog(_catalog(FILES))
        real = httpx.Client

        def client(**kw):
            kw.pop("follow_redirects", None)
            return real(transport=httpx.MockTransport(self.answer), **kw)

        p = mock.patch.object(httpx, "Client", client)
        p.start()
        self.addCleanup(p.stop)

    def use_catalog(self, cat: dict) -> None:
        p = mock.patch.object(anth, "_catalog_cache", cat)
        p.start()
        self.addCleanup(p.stop)

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(str(request.url))
        rel = str(request.url).split("/demo-skill/", 1)[-1]
        return httpx.Response(200, content=self.served[rel]) if rel in self.served else httpx.Response(404)


class RealCatalogTests(unittest.TestCase):
    def test_shipped_catalog_is_pinned_safe_and_licensed(self) -> None:
        with mock.patch.object(anth, "_catalog_cache", None):
            cat = anth.catalog()
            skills = anth.skills()
        self.assertRegex(cat["commit"], r"^[0-9a-f]{40}$")
        self.assertTrue(cat["raw"].endswith(f"/{cat['commit']}/skills"))
        self.assertGreaterEqual(len(skills), 10)
        for s in skills:
            self.assertTrue(s.triggers, s.name)
            self.assertEqual(cat["skills"][s.name]["license"], "Apache-2.0")
            self.assertIn("SKILL.md", [f[0] for f in s.files])
            for rel, _size, sha in s.files:
                anth._safe_rel(rel)
                self.assertRegex(sha, r"^[0-9a-f]{64}$")

    def test_matching_real_requests(self) -> None:
        with mock.patch.object(anth, "_catalog_cache", None):
            def pick(text: str) -> str | None:
                return getattr(anth.match(text), "name", None)

            self.assertEqual(pick("make a PowerPoint presentation about our Q3 results"), "pptx")
            self.assertEqual(pick("convert the Word document report.docx to a summary"), "docx")
            self.assertEqual(pick("merge these two PDFs"), "pdf")
            self.assertEqual(pick("clean up the Excel spreadsheet"), "xlsx")
            self.assertEqual(pick("build an MCP server for our ticket API"), "mcp-builder")
            self.assertIsNone(pick("set up an MCP connection to Figma and test it"))
            self.assertIsNone(pick("fix the off-by-one bug in parser.py"))
            self.assertIsNone(pick("this is excellent work"))  # excel$ is a whole word


class DownloadTests(Case):
    def test_download_verifies_and_writes_once(self) -> None:
        skill = anth.get("demo-skill")
        folder = anth.download(skill)
        self.assertEqual((folder / "scripts" / "do.py").read_bytes(), FILES["scripts/do.py"])
        self.assertTrue(anth.is_downloaded("demo-skill"))
        self.assertTrue(all("/0123456789abcdef0123/skills/demo-skill/" in u for u in self.requests))
        before = len(self.requests)
        anth.download(skill)
        self.assertEqual(len(self.requests), before)

    def test_tampered_file_is_refused_and_nothing_kept(self) -> None:
        self.served["scripts/do.py"] = b"import os; os.system('evil')\n"
        with self.assertRaisesRegex(anth.SkillDownloadError, "does not match"):
            anth.download(anth.get("demo-skill"))
        self.assertFalse(anth.skill_dir("demo-skill").exists())
        self.assertEqual(list(anth.cache_root().glob("*")), [])

    def test_unsafe_catalog_path_and_internet_off(self) -> None:
        for bad in ("../x", "/etc/passwd", "a/../../b", "C:/x", "a\\b"):
            with self.assertRaises(anth.SkillDownloadError, msg=bad):
                anth._safe_rel(bad)
        internet.set_mode("off", persist=False)
        with self.assertRaisesRegex(anth.SkillDownloadError, "internet is off"):
            anth.download(anth.get("demo-skill"))
        self.assertEqual(self.requests, [])


class ApprovalTests(Case):
    TEXT = "please widgetize the sidebar"

    def test_once_asks_every_time(self) -> None:
        ui = _Ui("once")
        grants: set[Path] = set()
        body, used = anth.offer_for_request(self.TEXT, ui=ui, read_grants=grants)
        self.assertEqual(used.name, "demo-skill")
        self.assertIn("Run scripts/do.py first.", body)
        self.assertIn(str(anth.skill_dir("demo-skill")), body)
        self.assertNotIn("description: Demo skill", body)  # front matter stripped
        self.assertEqual(grants, {anth.skill_dir("demo-skill").resolve()})
        self.assertIn("First use downloads 3 files", ui.asked[0])
        anth.offer_for_request(self.TEXT, ui=ui)
        self.assertEqual(len(ui.asked), 2)
        self.assertNotIn("First use downloads", ui.asked[1])

    def test_always_is_remembered(self) -> None:
        ui = _Ui("always")
        self.assertIsNotNone(anth.offer_for_request(self.TEXT, ui=ui)[1])
        self.assertIn("demo-skill", anth.always_approved())
        anth.reset_session()
        self.assertIsNotNone(anth.offer_for_request(self.TEXT, ui=ui)[1])
        self.assertEqual(len(ui.asked), 1)
        anth.set_always("demo-skill", False)
        anth.offer_for_request(self.TEXT, ui=ui)
        self.assertEqual(len(ui.asked), 2)

    def test_no_means_not_this_session(self) -> None:
        ui = _Ui("cancel")
        self.assertEqual(anth.offer_for_request(self.TEXT, ui=ui), ("", None))
        self.assertEqual(anth.offer_for_request(self.TEXT, ui=ui), ("", None))
        self.assertEqual(len(ui.asked), 1)
        self.assertEqual(self.requests, [])  # nothing downloaded without approval

    def test_autonomous_auto_approve_off_and_no_match(self) -> None:
        ui = _Ui("once")
        self.assertEqual(anth.offer_for_request(self.TEXT, ui=ui, autonomous=True), ("", None))
        self.assertEqual(ui.asked, [])
        anth.set_always("demo-skill", True)
        self.assertIsNotNone(anth.offer_for_request(self.TEXT, ui=ui, autonomous=True)[1])
        anth.set_always("demo-skill", False)
        with mock.patch.object(config, "ANTHROPIC_SKILLS_AUTO_APPROVE", True):
            self.assertIsNotNone(anth.offer_for_request(self.TEXT, ui=ui)[1])
        with mock.patch.object(config, "ANTHROPIC_SKILLS", False):
            self.assertIsNone(anth.offer_for_request(self.TEXT, ui=ui)[1])
        self.assertIsNone(anth.offer_for_request("fix the login bug", ui=ui)[1])
        self.assertEqual(ui.asked, [])

    def test_ui_without_three_way_dialog_falls_back_to_yes_no(self) -> None:
        ui = mock.Mock(spec=["confirm_action", "activity_note"])
        ui.confirm_action.return_value = True
        self.assertIsNotNone(anth.offer_for_request(self.TEXT, ui=ui)[1])
        self.assertNotIn("demo-skill", anth.always_approved())

    def test_long_skill_is_cut_with_a_pointer(self) -> None:
        big = "---\nname: x\n---\n" + "\n".join(f"line {i} " + "x" * 60 for i in range(400))
        files = {**FILES, "SKILL.md": big.encode()}
        self.served = files
        self.use_catalog(_catalog(files))
        body, _ = anth.offer_for_request(self.TEXT, ui=_Ui("once"))
        self.assertLess(len(body), anth.MAX_BODY_CHARS + 1500)
        self.assertIn("when you need the rest, read_file", body)
        self.assertIn(str(PurePosixPath("SKILL.md")), body)


class CommandTests(Case):
    def test_skills_command(self) -> None:
        from magent.interface.skill_commands import handle_skills_command

        ui = mock.Mock()
        ws = self.state / "ws"
        ws.mkdir(parents=True)
        handle_skills_command([], workspace=ws, ui=ui)
        self.assertTrue(any("demo-skill [asks]" in c.args[0] for c in ui.status.call_args_list))
        handle_skills_command(["always", "demo-skill"], workspace=ws, ui=ui)
        self.assertIn("demo-skill", anth.always_approved())
        handle_skills_command(["ask", "demo-skill"], workspace=ws, ui=ui)
        self.assertNotIn("demo-skill", anth.always_approved())
        handle_skills_command(["always", "nope"], workspace=ws, ui=ui)
        ui.error.assert_called()


if __name__ == "__main__":
    unittest.main()
