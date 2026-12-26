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
    if args[:1] in (["setup"], ["doctor"], ["provider"], ["internet"]):
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.reconfigure(errors="replace")  # legacy Windows consoles (cp1252)
            except (AttributeError, ValueError):
                pass
    if args[:1] == ["setup"]:
        from magent.core.setup_wizard import run as setup_run

        return setup_run(args[1:])
    if args[:1] == ["provider"]:
        from magent.core.provider_cli import run as provider_run

        return provider_run(args[1:])
    if args[:1] == ["internet"]:
        from magent.security.internet import cli_run

        return cli_run(args[1:])
    if args[:1] == ["doctor"]:
        from magent.core.doctor import run as doctor_run

        return doctor_run(args[1:])
    if argv is not None:
        sys.argv = [sys.argv[0], *argv]
    from magent.main import main as app_main

    return app_main()
