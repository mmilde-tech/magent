# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from magent import config
from magent.core.step_trace import StepRecorder, on_guidance


class StepTraceTests(unittest.TestCase):
    def test_recorder_writes_events(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp) / "logs"
            log_dir.mkdir()
            old = config.STATE_DIR
            try:
                config.STATE_DIR = Path(tmp)
                config.STEP_TRACE_ENABLED = True
                seen: list[tuple[str, str]] = []

                def on_tl(event: str, label: str) -> None:
                    seen.append((event, label))

                with StepRecorder("abc", on_timeline=on_tl):
                    on_guidance("Syntax verification blocked")
                    rec = __import__("magent.core.step_trace", fromlist=["active_recorder"]).active_recorder()
                    self.assertIsNotNone(rec)
                    rec.step_started(1)
                    rec.tool_invocation("read_file", path="index.html", ok=True)

                path = log_dir / "step-events.jsonl"
                path.parent.mkdir(parents=True, exist_ok=True)
                # _logs_dir uses STATE_DIR/logs
                ev_path = config.STATE_DIR / "logs" / "step-events.jsonl"
                self.assertTrue(ev_path.is_file())
                lines = ev_path.read_text(encoding="utf-8").strip().splitlines()
                self.assertGreaterEqual(len(lines), 3)
                types = {json.loads(ln)["event"] for ln in lines}
                self.assertIn("step_started", types)
                self.assertIn("tool_invocation", types)
                self.assertIn("guidance_injected", types)
                self.assertTrue(any(e == "step_started" for e, _ in seen))
            finally:
                config.STATE_DIR = old


if __name__ == "__main__":
    unittest.main()