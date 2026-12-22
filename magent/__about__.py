# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Single source of the mAgent version (pyproject reads it; Desktop reports it as core_version)."""

__version__ = "0.2.0"

# Bumped when the Python API that mAgent Desktop's bridge uses changes incompatibly.
__api_version__ = 1
