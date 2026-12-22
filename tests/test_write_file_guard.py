from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.security.backups import BackupStore
from magent.tools import filesystem as fs
from magent.tools.write_file_guard import (
    peek_write_file_path,
    write_file_arguments_unsafe,
    write_file_overwrite_blocked,
    write_file_stream_hint,
    write_file_whole_file_risk,
)


class WriteFileGuardTests(unittest.TestCase):
    def test_truncated_json_blocks(self) -> None:
        raw = '{"path":"a.py","content":"print(1'
        err = write_file_arguments_unsafe(raw, '{"path":"a.py","content":""}')
        self.assertIsNotNone(err)
        self.assertIn("truncat", err.lower())

    def test_valid_json_allowed(self) -> None:
        raw = '{"path":"a.py","content":"print(1)\\n"}'
        self.assertIsNone(write_file_arguments_unsafe(raw, raw))

    def test_peek_path_partial_json(self) -> None:
        partial = '{"path":"styles.css","content":"body {'
        self.assertEqual(peek_write_file_path(partial), "styles.css")

    def test_stream_hint_large_existing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            big = ws / "big.css"
            big.write_text("x" * 9000, encoding="utf-8")
            hint = write_file_stream_hint(ws, '{"path":"big.css","content":"')
            self.assertIsNotNone(hint)
            self.assertIn("edit_file", hint)

    def test_whole_file_risk_blocks_short_content(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            path = ws / "big.css"
            path.write_text("a" * 9000, encoding="utf-8")
            err = write_file_whole_file_risk(ws, "big.css", "short")
            self.assertIsNotNone(err)
            self.assertIn("edit_file", err)

    def test_whole_file_risk_allows_full_replace(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            body = "a" * 9000
            path = ws / "big.css"
            path.write_text(body, encoding="utf-8")
            self.assertIsNone(write_file_whole_file_risk(ws, "big.css", body))

    def test_block_moved_to_its_own_file_is_allowed(self) -> None:
        script = "".join(f"  const planet{i} = makePlanet({i}, 'orbit-{i}');\n" for i in range(300))
        head = "<!doctype html>\n<html>\n<body>\n<canvas id=\"c\"></canvas>\n"
        page = head + "<script type=\"module\">\n" + script + "</script>\n</body>\n</html>\n"
        short = head + "<script type=\"module\" src=\"app.js\"></script>\n</body>\n</html>\n"
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(page, encoding="utf-8")
            # Not moved yet: the block would be lost.
            self.assertIsNotNone(write_file_whole_file_risk(ws, "index.html", short))
            (ws / "app.js").write_text(script, encoding="utf-8")
            self.assertIsNone(write_file_whole_file_risk(ws, "index.html", short))
            # Cut off before the end, or a placeholder instead of the code: still blocked.
            self.assertIsNotNone(write_file_whole_file_risk(ws, "index.html", short[:-20]))
            lazy = short.replace("</body>", "<!-- ... -->\n</body>")
            self.assertIsNotNone(write_file_whole_file_risk(ws, "index.html", lazy))

    def test_placeholder_marker_blocks(self) -> None:
        err = write_file_overwrite_blocked(
            "header\n// ...\nfooter",
            "x" * 3000,
        )
        self.assertIsNotNone(err)
        self.assertIn("placeholder", err.lower())

    def test_shrink_blocks_large_file(self) -> None:
        old = "a" * 5000
        err = write_file_overwrite_blocked("small", old)
        self.assertIsNotNone(err)
        self.assertIn("smaller", err.lower())

    def test_allows_similar_size(self) -> None:
        old = "a" * 3000
        self.assertIsNone(write_file_overwrite_blocked(old.replace("a", "b"), old))

    def test_tool_write_preserves_file_on_block(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            backups = BackupStore(ws)
            path = ws / "big.py"
            original = "print(1)\n" + ("# line\n" * 400)
            path.write_text(original, encoding="utf-8")
            r = fs.tool_write_file(
                ws,
                "big.py",
                "def main():\n    # ... existing code ...\n    pass\n",
                PermissionMode.EDIT,
                backups,
            )
            self.assertFalse(r["success"])
            self.assertEqual(path.read_text(encoding="utf-8"), original)


if __name__ == "__main__":
    unittest.main()
