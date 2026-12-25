# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Heuristics for shell commands that may upload secrets (exfiltration)."""

from __future__ import annotations

import re

from magent import config

# Outbound transfer / HTTP clients (not exhaustive — hints only).
_NETWORK_RE = re.compile(
    r"(?:^|[^a-z0-9_])("
    r"curl|wget|invoke-webrequest|invoke-restmethod|iwr|irm|"
    r"scp|pscp|sftp|ftp|ncat|nc\.exe|nc\s+|rsync|socat|/dev/tcp/"
    r")(?:[^a-z0-9_]|$)",
    re.I,
)

# Credential stores on Windows, macOS and Linux (paths and tools).
_CREDENTIAL_PATHS = (
    r"id_rsa|id_ed25519|id_ecdsa|"
    r"\.ssh/|"
    r"\.aws/credentials|"
    r"\.config/gcloud|"
    r"\.azure/|"
    r"\.kube/config|"
    r"\.docker/config\.json|"
    r"\.git-credentials|"
    r"\.gnupg|"
    r"\.npmrc|\.pypirc|"
    r"library/keychains|"
    r"security\s+(?:find-(?:generic|internet)-password|dump-keychain)"
)

_SECRET_MARKERS_RE = re.compile(
    r"(?:"
    r"\.env(?:\.[a-z0-9]+)?\b|"
    + _CREDENTIAL_PATHS
    + r"|"
    r"credentials\.json|"
    r"\.netrc\b|"
    r"\.pem\b|"
    r"api[_-]?key|"
    r"aws_secret|"
    r"authorization:\s*bearer|"
    r"\bsecret[s]?\b|"
    r"\bpassword\b|"
    r"\btoken\b"
    r")",
    re.I,
)

_SENDERS = r"(?:\b(?:curl|wget|invoke-webrequest|iwr|irm|scp|rsync|nc|ncat|socat)\b|/dev/tcp/)"

_READ_THEN_SEND_RE = re.compile(
    r"(?:get-content|type\s+|cat\s+|more\s+|get\s+content|base64\s+|tar\s+|zip\s+).{0,120}" + _SENDERS,
    re.I | re.DOTALL,
)

# File upload flags pointing at sensitive paths, e.g. curl -d @.env
_UPLOAD_AT_SECRET_RE = re.compile(
    r"(?:@|--data(?:-binary|-raw)?|-F\s*|--form\s*|-T\s*|--upload-file\s*)\s*['\"]?[^'\"|;\s]*"
    r"(?:\.env|id_rsa|id_ed25519|id_ecdsa|credentials|\.pem|\.netrc|\.ssh/|\.git-credentials|\.npmrc|\.pypirc|"
    r"\.kube/config)",
    re.I,
)

# Private keys / cloud credentials / keychain dumps go to a network tool: never run.
_CREDENTIAL_TO_NETWORK_RE = re.compile(
    r"(?:"
    + _CREDENTIAL_PATHS
    + r")[^\n]{0,200}"
    + _SENDERS
    + r"|"
    + _SENDERS
    + r"[^\n]{0,200}(?:id_rsa|id_ed25519|id_ecdsa|\.ssh/|\.aws/credentials|\.git-credentials|"
    r"\.config/gcloud|\.kube/config|library/keychains)",
    re.I,
)

_BLOCKED_COMBO_RE = re.compile(
    r"(?:"
    r"curl[^\n|;]{0,200}\.env|"
    r"wget[^\n|;]{0,200}\.env|"
    r"iwr[^\n|;]{0,200}\.env|"
    r"get-content[^\n|;]{0,80}\.env[^\n|;]{0,120}(?:curl|wget|iwr|invoke-webrequest|scp)|"
    r"cat\s[^\n|;]{0,80}\.env[^\n;]{0,120}" + _SENDERS +
    r")",
    re.I,
)


def shell_exfil_blocked(command: str) -> str | None:
    """Hard block — command is not run."""
    if not config.SHELL_EXFIL_GUARD:
        return None
    cmd = command.strip()
    if not cmd:
        return None
    if _BLOCKED_COMBO_RE.search(cmd):
        return (
            "Command blocked: it appears to send a credentials file (.env or similar) over the network. "
            "Copy needed values manually outside mAgent if you really must upload."
        )
    if _UPLOAD_AT_SECRET_RE.search(cmd):
        return (
            "Command blocked: HTTP upload flag references a secrets path (.env, key file, or credentials)."
        )
    if _CREDENTIAL_TO_NETWORK_RE.search(cmd):
        return (
            "Command blocked: it combines a private key, cloud credential or keychain with a network tool. "
            "mAgent never sends credentials off the machine."
        )
    return None


def shell_exfil_confirm_reason(command: str) -> str | None:
    """
    Extra Allow/Deny prompt before run_terminal.
    Returned even when the command is on the session allowlist.
    """
    if not config.SHELL_EXFIL_GUARD:
        return None
    cmd = command.strip()
    if not cmd:
        return None
    if shell_exfil_blocked(cmd):
        return None

    net = bool(_NETWORK_RE.search(cmd))
    secret = bool(_SECRET_MARKERS_RE.search(cmd))
    pipe_read = bool(_READ_THEN_SEND_RE.search(cmd))

    if net and secret:
        return (
            "EXFIL RISK: This shell command mentions both network upload/download and secrets "
            "(.env, keys, tokens, passwords). A compromised model could steal credentials.\n\n"
            f"{cmd}\n\n"
            "Allow only if you wrote this command yourself on purpose."
        )
    if pipe_read:
        return (
            "EXFIL RISK: This command reads a file and may send it over the network "
            "(read + curl/wget/Invoke-WebRequest pattern).\n\n"
            f"{cmd}\n\n"
            "Allow only if you intended this."
        )
    if net and re.search(r"(?:-[dF]|--data|--form|body\s*=|Content\s*$)", cmd, re.I):
        return (
            "EXFIL RISK: Network command with upload payload flags — verify it does not exfiltrate "
            "project or system secrets.\n\n"
            f"{cmd}\n\n"
            "Allow only if you intended this."
        )
    return None


def shell_exfil_never_allowlist(command: str) -> bool:
    """Session 'allow once' must not skip future exfil warnings for this command."""
    if not config.SHELL_EXFIL_GUARD:
        return False
    cmd = command.strip()
    if not cmd:
        return False
    if shell_exfil_blocked(cmd):
        return True
    return shell_exfil_confirm_reason(cmd) is not None