# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import re
from collections.abc import Collection
from pathlib import Path

from magent import config
from magent.security.package_install import format_package_install_prompt, parse_install_command
from magent.security.permissions import can_run_shell
from magent.security.protected_paths import protected_path_reason, protected_path_reason_resolved
from magent.security.shell_exfil import shell_exfil_confirm_reason
from magent.security.workspace_guard import outside_read_target

# Tools that may read outside the workspace once the user approves the path.
OUTSIDE_READ_TOOLS = frozenset(
    {
        "list_directory",
        "find_files",
        "project_tree",
        "read_file",
        "read_block",
        "outline_file",
        "search_in_files",
        "find_references",
    }
)


def outside_read_request(
    name: str, args: dict, workspace: Path, read_grants: Collection[Path] = ()
) -> Path | None:
    """Outside path this call wants to read and the user has not approved yet."""
    if name not in OUTSIDE_READ_TOOLS:
        return None
    return outside_read_target(workspace, str(args.get("path") or "."), read_grants)


def _tool_path_candidates(name: str, args: dict) -> list[str]:
    paths: list[str] = []
    if name in ("write_file", "edit_file", "apply_patch", "delete_file", "inline_scripts"):
        paths.append(str(args.get("path", "") or ""))
    elif name == "rename_file":
        paths.append(str(args.get("old_path", "") or ""))
        paths.append(str(args.get("new_path", "") or ""))
    elif name == "move_file":
        paths.append(str(args.get("source_path", "") or ""))
        paths.append(str(args.get("destination_path", "") or ""))
    elif name == "copy_file":
        paths.append(str(args.get("source_path", "") or ""))
        paths.append(str(args.get("destination_path", "") or ""))
    return [p for p in paths if p.strip()]


def tool_needs_confirmation(
    name: str,
    arguments_json: str,
    *,
    workspace: Path | None = None,
    permission=None,
    allowed_shell_commands: frozenset[str] | set[str] | None = None,
    relax_shell_confirm: bool = False,
    read_grants: Collection[Path] = (),
) -> tuple[bool, str, object | None]:
    """Return (needs_confirm, human-readable reason, optional PackageInstallRequest)."""
    try:
        args = json.loads(arguments_json) if arguments_json else {}
    except json.JSONDecodeError:
        return True, "Malformed tool arguments", None

    for path in _tool_path_candidates(name, args):
        reason = (
            protected_path_reason_resolved(workspace, path)
            if workspace is not None
            else protected_path_reason(path)
        )
        if reason:
            return True, reason, None

    if workspace is not None:
        outside = outside_read_request(name, args, workspace, read_grants)
        if outside is not None:
            scope = "this folder and everything in it" if outside.is_dir() else "this file"
            return (
                True,
                f"Read outside the workspace?\n{outside}\n"
                f"({name} — allows reading {scope} until you quit mAgent. "
                "File edits stay limited to the workspace.)",
                None,
            )

    if name == "delete_file":
        return True, f"Delete file: {args.get('path', '?')}", None

    if name == "run_terminal":
        cmd = str(args.get("command", ""))
        lower = cmd.lower()
        exfil_reason = shell_exfil_confirm_reason(cmd)
        if exfil_reason:
            return True, exfil_reason, None
        pkg = parse_install_command(cmd)
        if pkg and pkg.is_install:
            return True, format_package_install_prompt(pkg), pkg
        risky = [
            r"\bpip\s+install\b",
            r"\bnpm\s+install\b",
            r"\byarn\s+add\b",
            r"\bpnpm\s+add\b",
            r"remove-item\s+.+\s+-recurse",
            r"\brm\s+(-[a-zA-Z]*f[a-zA-Z]*\s+|\s+-[a-zA-Z]*f)",
            r"\brm\s+[^\n|;]*(/|~|\$HOME)",
            r"\brm\s+-\w*f\w*\s+",
            r"find\s+.+\s+-delete",
            r"\bsudo\b",
            r"\bmkfs\b",
            r"\bdd\s+if=",
            r"shutil\.rmtree",
            r"os\.remove\s*\(",
            r"\bdel\s+/[fs]",
            r"(?:^|[;&|]\s*)format(?:\s|$)",
            r"git\s+push",
            r"git\s+reset\s+--hard",
            r"curl\s+.+\|\s*(sh|bash|zsh)",
            r"wget\s+.+\|\s*(sh|bash|zsh)",
            # POSIX / macOS: permissions, persistence, keychain, system settings
            r"\bchmod\s+(?:-[rR]\s+)?0?777\b",
            r"\bchmod\s+[ugoa]*\+s\b",
            r"\bchown\s+-[rR]\b",
            r"(?:^|[;&|]\s*)su(?:\s|$)",
            r"\blaunchctl\s+(?:load|bootstrap|submit|enable)\b",
            r"\bcrontab\s+(?!-l\b)",
            r"\bsystemctl\s+(?:--user\s+)?(?:enable|disable|start|stop|restart|mask)\b",
            r"\bsecurity\s+(?:find-(?:generic|internet)-password|dump-keychain|export)\b",
            r"\bdefaults\s+write\b",
            r">>?\s*['\"]?(?:~|\$home)?/?[^\s'\"]*\.(?:bashrc|zshrc|bash_profile|zprofile|profile)\b",
            r"(?:>|\btee\s+(?:-a\s+)?)\s*/etc/",
        ]
        for pat in risky:
            if re.search(pat, lower):
                return True, f"Shell command may be destructive or install packages:\n{cmd}", None
        if len(cmd) > 400:
            return True, "Long shell command", None
        if (
            not relax_shell_confirm
            and config.SHELL_CONFIRM_EVERY
            and permission is not None
            and can_run_shell(permission)
            and cmd
            and (allowed_shell_commands is None or cmd not in allowed_shell_commands)
        ):
            stays = (
                "It keeps running in the background until it is stopped.\n"
                if str(args.get("background")).lower() == "true"
                else ""
            )
            return (
                True,
                f"Run shell command in workspace?\n{cmd}\n{stays}"
                "(Allow once — same command skips confirm this session.)",
                None,
            )
        return False, "", None

    if name == "run_tests":
        if workspace is None:
            return True, "Run project tests?", None
        from magent.core.project_test_runner import detected_test_command

        cmd = detected_test_command(workspace)
        if (
            config.SHELL_CONFIRM_EVERY
            and cmd
            and (allowed_shell_commands is None or cmd not in allowed_shell_commands)
        ):
            return (
                True,
                f"Run project tests?\n{cmd}\n(Allow this session — same command skips confirm until you quit mAgent.)",
                None,
            )
        return False, "", None

    if name == "run_check":
        kind = str(args.get("kind", "") or "")
        path = str(args.get("path", "") or "")
        if workspace is None:
            return True, f"Run project check {kind}?", None
        from magent.tools.run_check import run_check_command_label

        cmd = run_check_command_label(workspace, kind, path)
        if (
            config.SHELL_CONFIRM_EVERY
            and cmd
            and (allowed_shell_commands is None or cmd not in allowed_shell_commands)
        ):
            return (
                True,
                f"Run project check?\n{cmd}\n(Allow once — same check skips confirm this session.)",
                None,
            )
        return False, "", None

    if name == "git_commit":
        return True, f"Git commit: {args.get('message', '')[:120]}", None

    if name == "mcp_status":
        return False, "", None
    if name == "mcp_add_server":
        # Always: the definition starts a program or connects to a service.
        from magent.tools.mcp_setup import describe_add

        return True, describe_add(args), None
    if name == "mcp_test_server":
        if workspace is None:
            return bool(str(args.get("tool") or "").strip()), "Run an MCP tool as a test?", None
        from magent.tools.mcp_setup import test_call_needs_confirm

        reason = test_call_needs_confirm(workspace, args)
        return bool(reason), reason, None
    if name.startswith("mcp__") and workspace is not None:
        from magent.core.mcp_hub import mcp_tool_auto_approved

        if mcp_tool_auto_approved(workspace, name):
            return False, "", None
        return (
            True,
            (
                f"Run MCP tool {name}?\n{arguments_json[:2000]}"
                + ("\n… (arguments truncated)" if len(arguments_json) > 2000 else "")
            ),
            None,
        )

    return False, "", None
