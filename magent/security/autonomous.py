# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""AUTONOMOUS permission: never prompt; allow work inside the workspace, refuse the rest.

Meant for unattended runs (overnight fix loops). Every action that would normally show an
Allow/Deny dialog is decided here instead:

* allowed — file edits/deletes in the workspace, shell commands, local package installs,
  tests/checks, git commit, edit previews, smoke-fix passes;
* refused — secrets/.git/MCP config paths, reads outside the workspace, secret-exfil shell
  patterns, global package installs, sudo/disk/format, git push, discarding all uncommitted
  changes, deleting branches or .git, running downloaded code, recursive deletes that point
  outside the workspace (or at an unexpanded $variable), unapproved MCP tools, adding MCP servers.

A refusal goes back to the model as a tool error so the run continues instead of waiting.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from magent.config import PermissionMode
from magent.platform import is_posix

DENY_HINT = (
    "Do not retry it. Continue with another approach that stays inside the workspace, "
    "or leave a note for the user in your final summary."
)

# Shell patterns refused outright (no user is there to approve them).
_HARD_DENY_SHELL: tuple[tuple[str, str], ...] = (
    (r"\bsudo\b", "sudo"),
    (r"\brunas\b", "runas"),
    (r"\bmkfs\b", "disk format"),
    (r"\bdd\s+if=", "raw disk write (dd)"),
    (r"(?:^|[;&|]\s*)format(?:\s|$)", "disk format"),
    (r"\bdiskpart\b", "diskpart"),
    (r"\bshutdown\b|\brestart-computer\b|\bstop-computer\b", "shutdown/restart"),
    # git push, also with options before the subcommand (git -c k=v push, git -C dir push)
    (r"\bgit(?:\s+-c\s+\S+|\s+--?[\w-]+(?:=\S+)?)*\s+push\b", "git push"),
    (r"\bgit\s+reset\s+--hard\b", "git reset --hard"),
    (r"\bgit\s+clean\s+-\w*f", "git clean -f"),
    (r"\bgit\s+checkout\s+--\s+\.(?:\s|$)|\bgit\s+restore\s+(?:--?[\w-]+\s+)*\.(?:\s|$)", "discarding all uncommitted changes"),
    (r"\bgit\s+branch\s+(?:-\w*d\w*|--delete)\b", "deleting a git branch"),
    (r"(curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b.+\|\s*(sh|bash|zsh|iex|invoke-expression|python)", "download piped into a shell"),
    # iex (iwr …) / iex ((New-Object Net.WebClient).DownloadString(…)): run downloaded code, no pipe
    (r"\b(iex|invoke-expression)\b.*\b(iwr|irm|invoke-webrequest|invoke-restmethod|downloadstring|curl|wget)\b", "running downloaded code"),
    (r"\b(reg|set-itemproperty|new-itemproperty)\b.*\bhk(lm|cu|ey_)", "registry change"),
    (r"\bsetx\b|\[environment\]::setenvironmentvariable", "permanent environment change"),
    # POSIX / macOS
    (r"\bdoas\b|(?:^|[;&|]\s*)su(?:\s|$)", "switching user (doas/su)"),
    (r"(?:^|[;&|]\s*)(?:reboot|halt|poweroff)(?:\s|$)", "shutdown/restart"),
    (r"\bdiskutil\s+(?:erase\w*|partition\w*|zero\w*|secureerase|reformat|apfs\s+delete\w*)\b", "disk format"),
    (r"\bcsrutil\b|\bspctl\s+--master-disable\b|\bnvram\b", "system security setting"),
    (r"\blaunchctl\s+(?:load|bootstrap|submit|enable)\b", "launchd persistence"),
    (r"\bcrontab\s+(?!-l\b)", "cron persistence"),
    (r"\bsystemctl\s+(?:--user\s+)?(?:enable|disable|start|stop|restart|mask)\b", "service change"),
    (r"\bsecurity\s+(?:find-(?:generic|internet)-password|dump-keychain|export)\b", "keychain access"),
    (r"\bdefaults\s+write\b", "system settings change"),
    (r"\bchmod\s+(?:-r\s+)?0?777\b|\bchmod\s+[ugoa]*\+s\b", "unsafe permission change"),
    (r">>?\s*['\"]?(?:~|\$home)?/?[^\s'\"]*\.(?:bashrc|zshrc|bash_profile|zprofile|profile)\b", "shell profile change"),
    (r"(?:>|\btee\s+(?:-a\s+)?)\s*/etc/", "writing to /etc"),
)

# Recursive / forced deletes: allowed only when every target stays inside the workspace.
_RECURSIVE_DELETE = re.compile(
    r"\brm\b[^;&|]*\s--?(?:\w*[rf]\w*|recursive|force)\b|\bremove-item\b.*-recurse|\brmdir\s+/s|\brd\s+/s|\bdel\s+/[fsq]|"
    r"shutil\.rmtree|\bfind\b.+-delete",
    re.I,
)
_HOME_MARKERS = ("~", "$home", "$env:userprofile", "%userprofile%", "$env:home")
# $dir, ${X}, $(cmd), %VAR%, `cmd`: the target is only known when the shell runs it.
_UNEXPANDED = re.compile(r"\$|%\w+%|`")
_ROOT_TOKENS = frozenset({".", "./", ".\\", "*", "./*", ".\\*", "*.*"})


@dataclass(frozen=True)
class AutonomousDecision:
    allow: bool
    why: str = ""

    def error_result(self) -> dict[str, Any]:
        return {
            "success": False,
            "error": f"Blocked by AUTONOMOUS mode: {self.why}. {DENY_HINT}",
            "autonomous_denied": True,
        }


def is_autonomous(mode: PermissionMode | None) -> bool:
    return mode == PermissionMode.AUTONOMOUS


def _shell_decision(cmd: str, pkg_req: object | None, workspace: Path | None) -> AutonomousDecision:
    from magent.security.shell_exfil import shell_exfil_confirm_reason

    if shell_exfil_confirm_reason(cmd):
        return AutonomousDecision(False, "command looks like it could send secrets off the machine")
    if pkg_req is not None and getattr(pkg_req, "global_install", False):
        return AutonomousDecision(False, "global / user-site package install (only project-local installs are allowed)")
    lower = cmd.lower()
    for pat, label in _HARD_DENY_SHELL:
        if re.search(pat, lower):
            return AutonomousDecision(False, f"{label} is never run unattended")
    if _RECURSIVE_DELETE.search(lower) and re.search(r"(?:^|[\s/\\'\"])\.git(?:[\s/\\'\"]|$)", lower):
        return AutonomousDecision(False, "deleting the .git folder (repository history)")
    if _RECURSIVE_DELETE.search(lower) and _delete_reaches_outside(cmd, workspace):
        return AutonomousDecision(False, "recursive delete that points outside the workspace")
    return AutonomousDecision(True)


def _delete_reaches_outside(cmd: str, workspace: Path | None) -> bool:
    """True if a recursive delete targets the workspace root itself or anything outside it."""
    if workspace is None:
        return True
    ws = workspace.resolve()
    is_find = bool(re.search(r"\bfind\b", cmd, re.I))
    for raw in re.split(r"[\s;|&,()]+", cmd):
        if _UNEXPANDED.search(raw):
            return True
        tok = raw.strip("'\"`")
        # flags (-rf, -Recurse) and cmd.exe switches (/s, /q)
        if not tok or tok.startswith("-") or re.fullmatch(r"/[a-z]", tok, re.I):
            continue
        low = tok.lower()
        if any(low.startswith(m) for m in _HOME_MARKERS):
            return True
        if low in _ROOT_TOKENS:
            if is_find:
                continue
            return True
        if is_posix() and re.match(r"(?:[a-z]:[\\/]|\\\\)", low):
            return True  # C:\Users or \\server\share: never inside a POSIX workspace
        try:
            p = Path(tok)
            target = (p if p.is_absolute() or p.anchor else ws / p).resolve()
        except (OSError, ValueError):
            continue
        if target != ws and ws not in target.parents:
            return True
        if target != ws and ".git" in target.relative_to(ws).parts:
            return True  # the repository's history
        if target == ws and not is_find:
            return True
    return False


def autonomous_tool_decision(
    name: str,
    arguments_json: str,
    *,
    workspace: Path | None,
    reason: str,
    pkg_req: object | None = None,
    read_grants: Collection[Path] = (),
) -> AutonomousDecision:
    """Decide a tool call that ``tool_needs_confirmation`` flagged, without asking anyone."""
    try:
        args = json.loads(arguments_json) if arguments_json else {}
    except json.JSONDecodeError:
        return AutonomousDecision(False, "malformed tool arguments")

    from magent.security.confirm import _tool_path_candidates, outside_read_request
    from magent.security.protected_paths import protected_path_reason, protected_path_reason_resolved

    for path in _tool_path_candidates(name, args):
        prot = (
            protected_path_reason_resolved(workspace, path)
            if workspace is not None
            else protected_path_reason(path)
        )
        if prot:
            return AutonomousDecision(False, f"protected path ({path})")

    if workspace is not None and outside_read_request(name, args, workspace, read_grants) is not None:
        return AutonomousDecision(False, "reading outside the workspace")

    if name == "run_terminal":
        return _shell_decision(str(args.get("command", "") or ""), pkg_req, workspace)

    if name == "mcp_add_server":
        return AutonomousDecision(False, "adding an MCP server starts programs or connects services; the user decides")
    if name.startswith("mcp__") or name == "mcp_test_server":
        return AutonomousDecision(
            False,
            "MCP tool is not on the auto-approve list (approve it once in MCP settings to use it unattended)",
        )

    # delete_file, git_commit, run_tests, run_check, long commands … stay inside the workspace.
    return AutonomousDecision(True)


class AutonomousUI:
    """Wraps a UI so any remaining Allow/Deny dialog is answered without a human.

    Structured tool calls are decided by ``autonomous_tool_decision`` before they get here;
    the prompts that reach this proxy are workspace-scoped (edit previews, smoke-fix passes,
    project tests, verify hooks), so they are approved and logged.
    """

    def __init__(self, inner: Any) -> None:
        self._inner = inner

    def __getattr__(self, item: str) -> Any:
        return getattr(self._inner, item)

    @property
    def inner(self) -> Any:
        return self._inner

    def _note(self, text: str) -> None:
        note = getattr(self._inner, "activity_note", None)
        if callable(note):
            note(text)

    @staticmethod
    def _first_line(reason: str) -> str:
        line = next((ln for ln in str(reason or "").splitlines() if ln.strip()), "")
        return line.strip()[:160]

    def confirm_action(self, reason: str) -> bool:
        self._note(f"Autonomous — auto-allowed: {self._first_line(reason)}")
        return True

    def confirm_full_shell(self, reason: str) -> bool:
        self._note(f"Autonomous — auto-allowed: {self._first_line(reason)}")
        return True

    def confirm_package_install(self, req: object, reason: str) -> bool:
        if getattr(req, "global_install", False):
            self._note("Autonomous — refused global package install.")
            return False
        self._note(f"Autonomous — auto-allowed: {self._first_line(reason)}")
        return True

    def confirm_skill_use(self, reason: str) -> str:
        self._note(f"Autonomous — skill not approved yet, not used: {self._first_line(reason)}")
        return "cancel"

    def confirm_project_test_run(self, reason: str, command: str) -> str:
        self._note(f"Autonomous — running project tests: {command[:160]}")
        return "once"


def wrap_ui_for_permission(ui: Any, mode: PermissionMode | None) -> Any:
    if is_autonomous(mode) and not isinstance(ui, AutonomousUI):
        return AutonomousUI(ui)
    return ui
