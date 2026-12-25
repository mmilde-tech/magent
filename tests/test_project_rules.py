from pathlib import Path

from magent.memory.project_rules import load_project_rules


def test_load_rules_from_local_agent(tmp_path: Path):
    rules_dir = tmp_path / ".local-agent"
    rules_dir.mkdir()
    (rules_dir / "rules.md").write_text("Always use 2-space indent.", encoding="utf-8")
    text = load_project_rules(tmp_path)
    assert "2-space indent" in text
    assert "rules.md" in text