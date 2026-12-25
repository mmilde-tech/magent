# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Plain-language + automatic edit-repair eval checks for any workspace."""

from __future__ import annotations

import re
from pathlib import Path

from magent import config
from magent.interface.terminal_ui import AgentUI
from magent.tools.run_edit_evals import tool_run_edit_evals

HARNESS_PATH_PREFIXES = (
    "magent/core/",
    "magent/tools/",
    "magent/evals/edit_repair/",
    "scripts/run_edit_evals.py",
    "scripts/run_evals.py",
    "tests/test_run_edit_evals.py",
    "tests/test_edit_syntax_revert.py",
    "tests/test_block_tools.py",
    "tests/test_patch_apply.py",
    "tests/test_fix_plan.py",
)

_LOCAL_FIXTURE_MARKERS = (
    ".local-agent/edit_repair/",
    "evals/edit_repair/fixtures/",
    "magent/evals/edit_repair/fixtures/",
)

_EDIT_EVAL_INTENT = re.compile(
    r"(?iu)\b("
    r"edit[- ]?repair\s+evals?|"
    r"run\s+(the\s+)?(edit[- ]?repair\s+)?evals?|"
    r"plumbing\s+evals?|"
    r"edit\s+reliability\s+evals?|"
    r"eval\s+suite\s+edit|"
    r"harness\s+evals?|"
    r"check\s+edit[- ]?repair\s+fixtures?|"
    r"run\s+magent\s+evals?|"
    r"run\s+project\s+(checks|evals)\s+on\s+magent"
    r")\b"
)

_DIRECT_CMD = re.compile(
    r"(?iu)^\s*(please\s+)?(run|execute|start|perform)\s+.*\b(eval|plumbing|checks?)\b"
)


def harness_paths_touched(
    touched_paths: set[str],
    workspace: Path | None = None,
) -> bool:
    """True only when editing the mAgent install tree (not any repo with a core/ folder)."""
    if not touched_paths:
        return False
    if workspace is None:
        return False
    from magent.evals.edit_repair.discover import is_magent_source_workspace

    if not is_magent_source_workspace(workspace):
        return False
    for raw in touched_paths:
        p = raw.replace("\\", "/").lstrip("./")
        for prefix in HARNESS_PATH_PREFIXES:
            if p == prefix.rstrip("/") or p.startswith(prefix):
                return True
    return False


def project_paths_touched(touched_paths: set[str]) -> bool:
    if not touched_paths:
        return False
    skip_ext = {".md", ".txt", ".json"}  # still check syntax on md/json when touched
    for raw in touched_paths:
        p = raw.replace("\\", "/").lstrip("./")
        if p.startswith(".local-agent/") and "edit_repair" not in p:
            continue
        lower = p.lower()
        if any(lower.endswith(ext) for ext in (".py", ".js", ".ts", ".html", ".css", ".scss", ".yaml", ".yml")):
            return True
        if any(lower.endswith(ext) for ext in skip_ext):
            return True
    return bool(touched_paths)


def parse_edit_eval_mode(user_text: str) -> str:
    t = (user_text or "").lower()
    if re.search(r"(?iu)\bworkspace\b", t) and "eval" in t:
        return "workspace"
    if re.search(r"(?iu)\blive\b", t) and "eval" in t:
        return "live"
    if re.search(r"(?iu)\b(suite|pytest)\b", t):
        return "suite"
    return "plumbing"


def user_edit_eval_intent(user_text: str) -> bool:
    return bool(_EDIT_EVAL_INTENT.search(user_text or ""))


def user_edit_eval_direct_request(user_text: str) -> bool:
    if not user_edit_eval_intent(user_text):
        return False
    text = (user_text or "").strip()
    if len(text) > 400:
        return False
    if _DIRECT_CMD.search(text):
        return True
    lowered = text.lower()
    shortcuts = (
        "run edit eval",
        "run plumbing",
        "edit repair eval",
        "plumbing eval",
        "edit-repair eval",
        "verify my edits",
        "run project checks",
    )
    if any(lowered.startswith(s) or lowered == s for s in shortcuts):
        return True
    if len(text) < 120 and "fix" not in lowered and "edit_file" not in lowered:
        return True
    return False


def format_eval_result_message(result: dict) -> str:
    mode = result.get("mode", "?")
    if result.get("success"):
        head = f"Edit-repair evals ({mode}): passed."
    else:
        head = f"Edit-repair evals ({mode}): failed — {result.get('error', '?')}"
    body = (result.get("output") or "").strip()
    if not body and result.get("json"):
        import json

        body = json.dumps(result["json"], indent=2)[:4000]
    if body:
        return f"{head}\n\n{body[:8000]}"
    return head


def run_edit_evals_for_user(
    workspace: Path,
    user_text: str,
    ui: AgentUI,
    permission: object,
):
    from magent.core.execution_loop import AgentRunResult
    from magent.config import PermissionMode

    mode = parse_edit_eval_mode(user_text)
    ui.status(f"Running edit-repair evals ({mode})…")
    result = tool_run_edit_evals(
        workspace,
        mode=mode,
        permission=permission if isinstance(permission, PermissionMode) else PermissionMode.EDIT,
    )
    msg = format_eval_result_message(result)
    if result.get("success"):
        ui.status(msg.split("\n", 1)[0])
        for line in (result.get("output") or "").splitlines()[:40]:
            if line.strip():
                ui.activity_note(line.strip()[:300])
    else:
        ui.error(msg.split("\n", 1)[0])
        for line in (result.get("output") or "").splitlines()[:20]:
            if line.strip():
                ui.activity_note(line.strip()[:300])
    return AgentRunResult(
        result.get("success", False),
        assistant_text=msg,
        iterations=0,
        error=None if result.get("success") else result.get("error"),
    )


def try_immediate_edit_eval_turn(
    workspace: Path,
    user_text: str,
    ui: AgentUI,
    permission: object,
):
    if not user_edit_eval_direct_request(user_text):
        return None
    return run_edit_evals_for_user(workspace, user_text, ui, permission)


def auto_verify_mode_for_turn(
    touched_paths: set[str],
    workspace: Path | None = None,
) -> str:
    """Harness repo edits → fixture plumbing; user projects → syntax on touched files only."""
    return "plumbing" if harness_paths_touched(touched_paths, workspace) else "workspace"


def should_block_turn_on_auto_verify_failure(
    mode: str,
    touched_paths: set[str],
    result: dict,
    workspace: Path | None = None,
) -> bool:
    """User apps: block only on broken syntax in touched files; harness: block on fixture regressions."""
    if config.EDIT_EVALS_AUTO_STRICT:
        return True
    payload = result.get("json")
    if not isinstance(payload, dict):
        return False
    harness = harness_paths_touched(touched_paths, workspace)
    if mode == "plumbing" and harness and config.EDIT_EVALS_AUTO_STRICT_HARNESS:
        fix = payload.get("fixtures") or {}
        if fix.get("no_fixtures"):
            ws = payload.get("workspace") or {}
            return bool(ws.get("syntax_failed"))
        if not fix.get("success", True):
            return True
        ws = payload.get("workspace") or {}
        if config.EDIT_EVALS_AUTO_BLOCK_WORKSPACE_SYNTAX and ws.get("syntax_failed"):
            return True
        return False
    if mode == "workspace":
        if config.EDIT_EVALS_AUTO_BLOCK_WORKSPACE_SYNTAX and payload.get("syntax_failed"):
            return True
        if (
            config.EDIT_EVALS_AUTO_BLOCK_WORKSPACE_TESTS
            and payload.get("tests_ran")
            and payload.get("tests_passed") is False
        ):
            return True
    return False


def post_turn_auto_plumbing(
    workspace: Path,
    touched_paths: set[str],
    ui: AgentUI,
    permission: object,
) -> tuple[bool, str | None]:
    """Automatic verification after a turn — user does not run scripts or slash commands."""
    if not config.EDIT_EVALS_AUTO_PLUMBING:
        return False, None
    if not project_paths_touched(touched_paths):
        return False, None
    from magent.config import PermissionMode

    mode = auto_verify_mode_for_turn(touched_paths, workspace)
    if mode == "plumbing":
        ui.activity_note("Harness regression checks (fixtures + touched files)…")
    else:
        ui.activity_note("Verifying syntax on files you edited…")
    result = tool_run_edit_evals(
        workspace,
        mode=mode,
        permission=permission if isinstance(permission, PermissionMode) else PermissionMode.EDIT,
        timeout_sec=180,
        touched_paths=sorted(touched_paths),
        include_bundled_fixtures=harness_paths_touched(touched_paths, workspace),
    )
    if result.get("success"):
        ui.status("Automatic verification: passed")
        return False, None
    ui.error("Automatic verification failed")
    for line in (result.get("output") or "").splitlines()[:15]:
        if line.strip():
            ui.activity_note(line.strip()[:300])
    block = should_block_turn_on_auto_verify_failure(mode, touched_paths, result, workspace)
    if block:
        ui.status("Turn blocked — fix verification failures before claiming done.")
        return True, format_eval_result_message(result)
    return False, (
        "_(mAgent: some automatic checks failed (non-blocking). "
        "Ask to fix if the app still looks wrong — no shell commands needed.)_"
    )