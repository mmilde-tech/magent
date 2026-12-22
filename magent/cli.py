# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Console entry point (``magent`` command, ``python -m magent``)."""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] in (["--version"], ["-V"]):
        from magent.__about__ import __version__

        print(f"mAgent {__version__}")
        return 0
    if argv is not None:
        sys.argv = [sys.argv[0], *argv]
    from magent.main import main as app_main

    return app_main()
