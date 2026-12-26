# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""OS keychain access (Windows Credential Manager, macOS Keychain, Secret Service) via ``keyring``.

Every call is best effort: ``set`` returns False when there is no usable keychain or the value does not fit
(Windows limits one credential to ~2.5 KB), and the caller keeps its private-file fallback.
``MAGENT_KEYRING=0`` turns the keychain off (tests, headless servers without a keyring daemon).
"""

from __future__ import annotations

import os
from typing import Any

SERVICE = "mAgent"


def _backend() -> Any | None:
    if os.environ.get("MAGENT_KEYRING", "1").strip().lower() in ("0", "false", "no", "off"):
        return None
    try:
        import keyring
    except Exception:
        return None
    try:
        from keyring.backends.fail import Keyring as FailKeyring

        if isinstance(keyring.get_keyring(), FailKeyring):
            return None
    except Exception:
        pass
    return keyring


def available() -> bool:
    return _backend() is not None


def get(account: str, service: str = SERVICE) -> str | None:
    kr = _backend()
    if kr is None:
        return None
    try:
        return kr.get_password(service, account)
    except Exception:
        return None


def set(account: str, value: str, service: str = SERVICE) -> bool:  # noqa: A001 - mirrors keyring API
    """Store and read back; False when the keychain refused or changed the value."""
    kr = _backend()
    if kr is None:
        return False
    try:
        kr.set_password(service, account, value)
        return kr.get_password(service, account) == value
    except Exception:
        return False


def delete(account: str, service: str = SERVICE) -> None:
    kr = _backend()
    if kr is None:
        return
    try:
        kr.delete_password(service, account)
    except Exception:
        pass
