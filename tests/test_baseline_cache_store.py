from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from magent import config
from magent.core.test_baseline_cache import _workspace_slug, load_cached_baseline, save_cached_baseline
from magent.core.test_regression_gate import ProjectTestBaseline


class BaselineCacheStoreTests(unittest.TestCase):
    def test_workspace_slug_stable_across_processes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            a = _workspace_slug(ws)
            b = _workspace_slug(ws)
            self.assertEqual(a, b)
            self.assertEqual(len(a), 16)

    def test_uses_temp_state_dir(self) -> None:
        with tempfile.TemporaryDirectory() as state_td:
            store = Path(state_td) / "test_regression_baselines"
            with patch.object(config, "STATE_DIR", Path(state_td)):
                from magent.core import test_baseline_cache as tbc

                with patch.object(tbc, "_STORE", store):
                    with tempfile.TemporaryDirectory() as td:
                        ws = Path(td)
                        baseline = ProjectTestBaseline(
                            cache_key="k1",
                            runner="pytest",
                            command="pytest -q",
                            ran=True,
                            success=True,
                        )
                        save_cached_baseline(baseline, ws)
                        loaded = load_cached_baseline(
                            ws, cache_key="k1", command="pytest -q"
                        )
                        self.assertIsNotNone(loaded)
                        self.assertEqual(len(list(store.iterdir())), 1)


if __name__ == "__main__":
    unittest.main()