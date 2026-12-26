# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Git network tools: fetch, pull (fast-forward only), clone, push — gated by the internet switch.

Safety: names are checked (no options, refspecs, ``+`` force or ``:`` delete); push never forces, never pushes
tags and never deletes; clone only into a new folder inside the workspace and only over https/ssh/git URLs.
Credentials come from the user's own git setup; git is never allowed to prompt in the terminal.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from magent.config import PermissionMode
from magent.security.permissions import can_write

MAX_OUT = 8_000
TIMEOUT = 180
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,200}$")
_URL = re.compile(r"^(?:https://|http://|ssh://|git://)[^\s]+$|^[A-Za-z0-9._-]+@[A-Za-z0-9.-]+:[^\s]+$")
_CREDS = re.compile(r"(https?://)[^/@\s]+@")


def _off_error() -> dict | None:
    from magent.security import internet

    if internet.mode() == "off":
        return {"success": False, "error": "Internet is off (private mode): git network commands are not allowed."}
    return None


def _safe(name: str) -> bool:
    return bool(_NAME.match(name)) and ".." not in name and not name.endswith((".lock", "/"))


def hide_credentials(text: str) -> str:
    return _CREDS.sub(r"\1***@", text or "")


def _git(workspace: Path, *args: str, timeout: int = TIMEOUT) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": os.environ.get("GIT_ASKPASS", "")}
    return subprocess.run(
        ["git", "-C", str(workspace.resolve()), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
        stdin=subprocess.DEVNULL,
    )


def _result(r: subprocess.CompletedProcess[str], **extra) -> dict:
    out = hide_credentials(((r.stdout or "") + (r.stderr or "")).strip())
    res = {"success": r.returncode == 0, "output": out[-MAX_OUT:], "exit_code": r.returncode, **extra}
    if r.returncode != 0 and ("terminal prompts disabled" in out or "could not read Username" in out):
        res["hint"] = "Git needs credentials: sign in once in a terminal (git credential manager or SSH key)."
    return res


def _is_repo(workspace: Path) -> bool:
    try:
        r = _git(workspace, "rev-parse", "--is-inside-work-tree", timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0 and "true" in (r.stdout or "")


def current_branch(workspace: Path) -> str:
    try:
        r = _git(workspace, "rev-parse", "--abbrev-ref", "HEAD", timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    name = (r.stdout or "").strip()
    return "" if name == "HEAD" else name


def remote_url(workspace: Path, remote: str) -> str:
    try:
        r = _git(workspace, "remote", "get-url", remote, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return hide_credentials((r.stdout or "").strip())


def describe(workspace: Path, name: str, args: dict) -> str:
    """What a git network tool call will do, in words, for the confirm dialog and the activity log."""
    remote = str(args.get("remote") or "origin")
    if name == "git_clone":
        return f"git clone {hide_credentials(str(args.get('url') or ''))} -> {args.get('directory') or '(new folder)'}"
    branch = str(args.get("branch") or "") or current_branch(workspace)
    where = f"{remote} ({remote_url(workspace, remote) or 'unknown URL'})"
    if name == "git_fetch":
        return f"git fetch from {where}"
    if name == "git_pull":
        return f"git pull --ff-only {branch} from {where}"
    lines = [f"git push {branch} to {where}"]
    try:
        r = _git(workspace, "log", "--oneline", "-20", f"{remote}/{branch}..HEAD", timeout=20)
        commits = (r.stdout or "").strip() if r.returncode == 0 else ""
        if r.returncode != 0:
            r = _git(workspace, "log", "--oneline", "-10", timeout=20)
            commits = "(new branch on the remote; latest commits)\n" + (r.stdout or "").strip()
    except (OSError, subprocess.TimeoutExpired):
        commits = ""
    if commits:
        lines.append("Commits:\n" + commits)
    return "\n".join(lines)


def tool_git_fetch(workspace: Path, permission: PermissionMode, remote: str = "origin") -> dict:
    if (err := _off_error()) is not None:
        return err
    if not _is_repo(workspace):
        return {"success": False, "error": "Not a git repository."}
    if not _safe(remote):
        return {"success": False, "error": f"Invalid remote name: {remote!r}"}
    return _result(_git(workspace, "fetch", "--no-recurse-submodules", remote))


def tool_git_pull(workspace: Path, permission: PermissionMode, remote: str = "origin", branch: str = "") -> dict:
    if (err := _off_error()) is not None:
        return err
    if not can_write(permission):
        return {"success": False, "error": "git_pull changes files: needs edit permission."}
    if not _is_repo(workspace):
        return {"success": False, "error": "Not a git repository."}
    branch = branch or current_branch(workspace)
    if not _safe(remote) or not _safe(branch):
        return {"success": False, "error": "Invalid remote or branch name."}
    res = _result(_git(workspace, "pull", "--ff-only", "--no-rebase", remote, branch))
    if not res["success"] and "Not possible to fast-forward" in res["output"]:
        res["hint"] = "Local and remote changes differ; ask the user how to merge (mAgent only fast-forwards)."
    return res


def tool_git_push(workspace: Path, permission: PermissionMode, remote: str = "origin", branch: str = "") -> dict:
    if (err := _off_error()) is not None:
        return err
    if not can_write(permission):
        return {"success": False, "error": "git_push needs edit permission."}
    if not _is_repo(workspace):
        return {"success": False, "error": "Not a git repository."}
    current = current_branch(workspace)
    branch = branch or current
    if not branch or not _safe(remote) or not _safe(branch):
        return {"success": False, "error": "Invalid remote or branch name (no options, refspecs or force)."}
    if branch != current:
        return {"success": False, "error": f"Only the current branch ({current or 'detached HEAD'}) can be pushed."}
    upstream = _git(workspace, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}", timeout=20)
    args = ["push", "--no-follow-tags"]
    if upstream.returncode != 0:
        args.append("--set-upstream")
    args += [remote, f"refs/heads/{branch}:refs/heads/{branch}"]
    res = _result(_git(workspace, *args))
    if not res["success"] and ("rejected" in res["output"] or "non-fast-forward" in res["output"]):
        res["hint"] = "The remote has newer commits: git_pull first. mAgent never force-pushes."
    return res


def tool_git_clone(workspace: Path, permission: PermissionMode, url: str, directory: str = "") -> dict:
    if (err := _off_error()) is not None:
        return err
    if not can_write(permission):
        return {"success": False, "error": "git_clone writes files: needs edit permission."}
    url = (url or "").strip()
    if not _URL.match(url) or url.startswith("-") or "::" in url:
        return {"success": False, "error": "Clone needs an https://, ssh:// or git@host:path URL."}
    name = directory.strip() or re.sub(r"\.git$", "", url.rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1])
    root = workspace.resolve()
    target = (root / name).resolve()
    if not name or name.startswith("-") or root not in target.parents:
        return {"success": False, "error": "Clone target must be a new folder inside the workspace."}
    if target.exists() and any(target.iterdir()):
        return {"success": False, "error": f"Folder already exists and is not empty: {name}"}
    r = subprocess.run(
        ["git", "clone", "--no-recurse-submodules", "--", url, str(target)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT * 2,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, stdin=subprocess.DEVNULL, cwd=str(root),
    )
    return _result(r, path=str(target.relative_to(root)))
