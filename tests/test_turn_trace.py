from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from magent.core.turn_trace import log_turn_begin, log_turn_end, new_turn_trace_id


class TurnTraceTests(unittest.TestCase):
    @patch("magent.core.turn_trace.config.TURN_TRACE_ENABLED", True)
    def test_writes_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with patch("magent.config.STATE_DIR", Path(td)):
                with patch("magent.core.turn_trace._logs_dir", lambda: Path(td)):
                    tid = new_turn_trace_id()
                    t0 = log_turn_begin(
                        tid,
                        user_preview="fix css",
                        primary_mode="surgical_visual",
                        workspace=Path(td),
                        model_id="test",
                    )
                    log_turn_end(
                        tid,
                        t0=t0,
                        success=True,
                        iterations=3,
                        tools=["read_file", "apply_patch"],
                        trust={"Syntax": "passed"},
                    )
                    lines = (Path(td) / "turn-trace.jsonl").read_text(encoding="utf-8").strip().splitlines()
                    self.assertEqual(len(lines), 2)
                    self.assertEqual(json.loads(lines[0])["event"], "turn_begin")


if __name__ == "__main__":
    unittest.main()