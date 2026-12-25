# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Deprecated aliases for the pre-0.3 top-level module names (``core``, ``config`` …).

mAgent Desktop and old scripts import ``core.execution_loop``, ``config`` and so on. After the move into the
``magent`` package those names only resolve when this shim is installed, and they resolve to **the same
module objects** as ``magent.core.…`` (``config`` is mutated at runtime, so a copy would split state).

Enable with ``magent._legacy_imports.install()`` or ``MAGENT_LEGACY_IMPORTS=1``. Removed in 1.1.
"""

from __future__ import annotations

import importlib
import importlib.abc
import importlib.util
import sys
import warnings

LEGACY_NAMES = ("core", "tools", "security", "interface", "memory", "evals", "config")


class _AliasLoader(importlib.abc.Loader):
    def create_module(self, spec):  # type: ignore[override]
        return importlib.import_module(f"magent.{spec.name}")

    def exec_module(self, module) -> None:  # already executed under its magent.* name
        return None


class _AliasFinder(importlib.abc.MetaPathFinder):
    _loader = _AliasLoader()

    def find_spec(self, fullname, path=None, target=None):  # type: ignore[override]
        if fullname.split(".", 1)[0] not in LEGACY_NAMES:
            return None
        if importlib.util.find_spec(f"magent.{fullname}") is None:
            return None
        return importlib.util.spec_from_loader(fullname, self._loader)


_FINDER = _AliasFinder()


def is_installed() -> bool:
    return _FINDER in sys.meta_path


def install(*, warn: bool = True) -> None:
    """Map the legacy top-level names onto ``magent.*`` (idempotent)."""
    if is_installed():
        return
    sys.meta_path.insert(0, _FINDER)
    if warn:
        warnings.warn(
            "Top-level imports such as 'core' and 'config' are deprecated; import 'magent.core' / "
            "'magent.config' instead. The legacy names will be removed in mAgent 1.1.",
            DeprecationWarning,
            stacklevel=2,
        )


def uninstall() -> None:
    """Remove the finder (tests). Already-imported aliases stay in ``sys.modules``."""
    while _FINDER in sys.meta_path:
        sys.meta_path.remove(_FINDER)
