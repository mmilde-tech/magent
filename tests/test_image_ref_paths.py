# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.core.vision import attachments_dir
from magent.core.image_ref_paths import extract_image_path_strings, resolve_user_image_paths


class ImageRefPathsTests(unittest.TestCase):
    def test_extract_quoted_windows_path_with_spaces(self) -> None:
        text = (
            'read the image "C:\\Users\\me\\Desktop\\Screenshot 2026-11-24 204831.png"'
        )
        found = extract_image_path_strings(text)
        self.assertEqual(len(found), 1)
        self.assertIn("Screenshot 2026-11-24 204831.png", found[0])

    def test_extract_unquoted_path(self) -> None:
        text = r"see C:\temp\shot.png please"
        found = extract_image_path_strings(text)
        self.assertEqual(found, [r"C:\temp\shot.png"])

    def test_extract_quoted_posix_path(self) -> None:
        text = 'use "/Users/me/Desktop/ref.png" as reference'
        found = extract_image_path_strings(text)
        self.assertEqual(found, ["/Users/me/Desktop/ref.png"])

    def test_long_file_url_does_not_hang(self) -> None:
        import time

        started = time.monotonic()
        text = "file:///E:/work/" + "folder/" * 60 + "index.html is blank"
        self.assertEqual(extract_image_path_strings(text), [])
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertEqual(extract_image_path_strings("see /tmp/a/shot.png"), ["/tmp/a/shot.png"])

    def test_extract_tilde_posix_path(self) -> None:
        text = "see '~/Pictures/shot.webp' please"
        found = extract_image_path_strings(text)
        self.assertEqual(found, ["~/Pictures/shot.webp"])

    def test_resolve_imports_copy_into_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as ws, tempfile.TemporaryDirectory() as desk:
            workspace = Path(ws)
            src = Path(desk) / "ref.png"
            src.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
            msg = f'use this image as a reference "{src}"'
            paths, errors = resolve_user_image_paths(workspace, msg)
            self.assertEqual(errors, [])
            self.assertEqual(len(paths), 1)
            self.assertTrue(paths[0].is_file())
            self.assertEqual(paths[0].parent.name, "attachments")
            att = attachments_dir(workspace).resolve()
            imported = paths[0].resolve()
            self.assertTrue(imported.is_file())
            self.assertEqual(imported.parent, att)
            self.assertTrue(str(imported).startswith(str(workspace.resolve())))

    def test_screenshot_marker_uses_attachment_not_workspace_root(self) -> None:
        with tempfile.TemporaryDirectory() as ws:
            workspace = Path(ws)
            att = workspace / ".local-agent" / "attachments"
            att.mkdir(parents=True, exist_ok=True)
            img = att / "clipboard_abc123.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
            msg = "[screenshot clipboard_abc123.png] fix contrast on cards"
            linked = [img]
            paths, errors = resolve_user_image_paths(workspace, msg, linked_paths=linked)
            self.assertEqual(errors, [])
            self.assertEqual(paths, [])

    def test_attachment_dir_resolved_without_linked(self) -> None:
        with tempfile.TemporaryDirectory() as ws:
            workspace = Path(ws)
            att = workspace / ".local-agent" / "attachments"
            att.mkdir(parents=True, exist_ok=True)
            img = att / "clipboard_xyz.png"
            img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
            msg = "fix from [screenshot clipboard_xyz.png]"
            paths, errors = resolve_user_image_paths(workspace, msg)
            self.assertEqual(errors, [])
            self.assertEqual(len(paths), 1)
            self.assertEqual(paths[0].resolve(), img.resolve())


if __name__ == "__main__":
    unittest.main()