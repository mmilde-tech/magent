# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""One version source: magent/__about__.py (pyproject reads it; Desktop reads config.__version__)."""

from __future__ import annotations

import tomllib
import unittest
from pathlib import Path

from magent import config


class VersionTests(unittest.TestCase):
    def test_pyproject_reads_version_from_about(self) -> None:
        pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
        with pyproject.open("rb") as fh:
            data = tomllib.load(fh)
        self.assertIn("version", data["project"]["dynamic"])
        self.assertNotIn("version", data["project"])
        self.assertEqual(
            data["tool"]["setuptools"]["dynamic"]["version"]["attr"], "magent.__about__.__version__"
        )

    def test_config_version_matches_about(self) -> None:
        from magent.__about__ import __version__

        self.assertEqual(config.__version__, __version__)
        import magent

        self.assertEqual(magent.__version__, __version__)


if __name__ == "__main__":
    unittest.main()
