# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Single source of the mAgent version (pyproject reads it; Desktop reports it as core_version)."""

__version__ = "0.4.1"

# Bumped when the Python API that mAgent Desktop's bridge uses changes (Desktop requires a minimum).
# 2 (0.4.0): core.provider_switch (provider_rows, switch_provider), core.usage.SESSION, providers.roles.
# 3 (0.4.1): security.internet (mode, set_mode, status_line, log_rows), AgentSession.internet_approved.
__api_version__ = 3
