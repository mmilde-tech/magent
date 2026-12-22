# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""config.__version__ (read by mAgent Desktop) must match the package version."""

from __future__ import annotations

import tomllib
import unittest
from pathlib import Path

import config


class VersionTests(unittest.TestCase):
    def test_config_version_matches_pyproject(self) -> None:
        pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
        with pyproject.open("rb") as fh:
            expected = tomllib.load(fh)["project"]["version"]
        self.assertEqual(config.__version__, expected)


if __name__ == "__main__":
    unittest.main()
