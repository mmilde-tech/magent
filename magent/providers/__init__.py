# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Model providers: where the agent's chat requests go.

The agent loop keeps OpenAI chat dicts as its internal format; a provider decides the endpoint, credentials and
which request extras are allowed. Today's env-only setups (``MAGENT_LLAMA_*`` / ``MAGENT_LM_STUDIO_HOST``) map to
an implicit provider with exactly the old behaviour.
"""

from magent.providers.base import KINDS, PRESETS, Provider
from magent.providers.registry import (
    active_provider,
    api_key,
    cloud_allowed,
    configured_providers,
    create_client,
    has_consent,
    implicit_provider,
    provider_of,
    record_consent,
)

__all__ = [
    "KINDS",
    "PRESETS",
    "Provider",
    "active_provider",
    "api_key",
    "cloud_allowed",
    "configured_providers",
    "create_client",
    "has_consent",
    "implicit_provider",
    "provider_of",
    "record_consent",
]
