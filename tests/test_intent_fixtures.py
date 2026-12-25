from __future__ import annotations

import unittest

from magent.evals.intent_eval import FIXTURES_DIR, load_intent_fixtures, run_intent_fixture


class IntentFixtureEvalTests(unittest.TestCase):
    def test_all_fixtures_pass(self) -> None:
        fixtures = load_intent_fixtures()
        self.assertGreaterEqual(len(fixtures), 20, "expected ~20 intent fixtures")
        failures: list[str] = []
        for fx in fixtures:
            fid = fx.get("id") or fx.get("_path", "?")
            errs = run_intent_fixture(fx)
            if errs:
                failures.append(f"{fid}: " + "; ".join(errs))
        if failures:
            self.fail("\n".join(failures))


class IntentFixtureCatalogTests(unittest.TestCase):
    def test_catalog_dir_exists(self) -> None:
        self.assertTrue(FIXTURES_DIR.is_dir(), str(FIXTURES_DIR))


if __name__ == "__main__":
    unittest.main()