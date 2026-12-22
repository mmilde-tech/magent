from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(os.environ["MAGENT_EVAL_WORKSPACE"]).resolve()
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

text = (ROOT / "ANSWER.md").read_text(encoding="utf-8") if (ROOT / "ANSWER.md").is_file() else ""
assert "mcp_tool_auto_approved" in text and "core/mcp_hub.py" in text.replace("\\", "/"), text[:300]
assert len(text) < 600, "ANSWER.md lists more than the answer"
print("ok")
