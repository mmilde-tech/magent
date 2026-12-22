from pathlib import Path

from magent.core.turn_integrity import (
    delivery_gate_issues,
    snapshot_html_digests_for_delivery,
)


def test_delivery_requires_byte_change(tmp_path: Path):
    html = tmp_path / "index.html"
    html.write_text("<!DOCTYPE html><html><body>v1</body></html>", encoding="utf-8")
    user = "change index.html body"
    before = snapshot_html_digests_for_delivery(tmp_path, user)
    issues = delivery_gate_issues(
        user_text=user,
        assistant_text="Done.",
        touched_paths={"index.html"},
        workspace=tmp_path,
        html_digests_before=before,
    )
    assert any("bytes are unchanged" in i for i in issues)