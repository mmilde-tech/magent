# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""mAgent — local-first coding agent that proves its disk changes."""

from __future__ import annotations

import os as _os

from magent.__about__ import __api_version__, __version__

__all__ = ["__version__", "__api_version__"]

if _os.environ.get("MAGENT_LEGACY_IMPORTS", "").strip().lower() in ("1", "true", "yes"):
    from magent import _legacy_imports

    _legacy_imports.install()
