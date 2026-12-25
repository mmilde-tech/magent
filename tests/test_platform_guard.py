# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""OS checks live only in magent/platform/ (Phase 2): the rest of mAgent must run unchanged on every OS."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "magent"

# What may only appear inside magent/platform/.
FORBIDDEN = re.compile(
    r"sys\.platform|os\.name\b|platform\.system\(|\btaskkill\b|\bwinreg\b|CREATE_NO_WINDOW|"
    r"CREATE_NEW_PROCESS_GROUP|os\.killpg|os\.startfile"
)

# Justified exceptions: path -> reason. Keep this list short.
ALLOWED: dict[str, str] = {}


def _code_lines(path: Path) -> list[tuple[int, str]]:
    out = []
    for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        out.append((no, line))
    return out


class PlatformGuardTests(unittest.TestCase):
    def test_no_os_checks_outside_platform_package(self) -> None:
        offenders: list[str] = []
        for path in sorted(PKG.rglob("*.py")):
            rel = path.relative_to(ROOT).as_posix()
            if rel.startswith("magent/platform/") or rel in ALLOWED:
                continue
            for no, line in _code_lines(path):
                if FORBIDDEN.search(line):
                    offenders.append(f"{rel}:{no}: {line.strip()}")
        self.assertEqual(
            offenders,
            [],
            "Move OS-specific code into magent/platform/ (or add a justified ALLOWED entry):\n"
            + "\n".join(offenders),
        )

    def test_legacy_shim_never_maps_platform(self) -> None:
        # A top-level 'platform' alias would shadow the standard library module.
        from magent._legacy_imports import LEGACY_NAMES

        self.assertNotIn("platform", LEGACY_NAMES)


if __name__ == "__main__":
    unittest.main()
