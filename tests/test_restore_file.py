# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
from pathlib import Path

from magent.config import PermissionMode
from magent.security.backups import BackupStore
from magent.tools.restore_file import tool_list_file_backups, tool_restore_file


def test_restore_file_round_trip() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp)
        f = ws / "scripts.js"
        f.write_text("version one", encoding="utf-8")
        store = BackupStore(ws)
        store.backup_before_write(f, "scripts.js", "write_file")
        f.write_text("version broken", encoding="utf-8")
        listed = tool_list_file_backups(ws, "scripts.js")
        assert listed["count"] >= 1
        out = tool_restore_file(ws, "scripts.js", PermissionMode.EDIT, store)
        assert out["success"] is True
        assert f.read_text(encoding="utf-8") == "version one"


def test_stability_intent_revert_and_extend() -> None:
    from magent.core.intent_signals import user_extend_existing_turn, user_revert_turn
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp)
        (ws / "index.html").write_text("<html></html>", encoding="utf-8")
        assert user_revert_turn("revert to previous state before the feature")
        assert not user_revert_turn("the preview is broken and the slider does not work")
        assert user_extend_existing_turn(
            "add new gradient layers to the generator", ws
        )


def test_broken_behavior_is_fix_not_revert() -> None:
    from magent.core.intent_signals import user_revert_turn, user_web_repair_turn

    msg = (
        "The preview is broken, opacity slider does not work, and add-gradient "
        "button does nothing — fix scripts.js."
    )
    assert not user_revert_turn(msg)
    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp)
        (ws / "index.html").write_text("<html></html>", encoding="utf-8")
        assert user_web_repair_turn(msg, ws)