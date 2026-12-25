from pathlib import Path

from magent.tools.edit_preview import build_edit_preview


def test_preview_edit_file(tmp_path: Path):
    f = tmp_path / "a.txt"
    f.write_text("hello\nworld\n", encoding="utf-8")
    prev = build_edit_preview(
        tmp_path,
        "edit_file",
        {"path": "a.txt", "old_string": "world", "new_string": "mars"},
    )
    assert prev["success"]
    assert prev["lines_removed"] >= 1
    assert prev["lines_added"] >= 1


def test_preview_write_new(tmp_path: Path):
    prev = build_edit_preview(
        tmp_path,
        "write_file",
        {"path": "new.js", "content": "export const x = 1;\n"},
    )
    assert prev["success"]
    assert "New file" in prev["summary"]


def test_eslint_config_detection(tmp_path: Path):
    from magent.tools.validator_capabilities import workspace_has_eslint_config

    assert not workspace_has_eslint_config(tmp_path)
    (tmp_path / "eslint.config.js").write_text("export default [];", encoding="utf-8")
    assert workspace_has_eslint_config(tmp_path)