# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

from pathlib import Path

from core.skills import discover_skills, ensure_skills_dirs, load_skill_body

MAX_PLAN_CHARS = 8_000
PLAN_REL = ".local-agent/plan.md"


def tool_list_skills(workspace: Path) -> dict:
    ensure_skills_dirs(workspace)
    entries = discover_skills(workspace)
    return {
        "success": True,
        "skills": [
            {
                "name": e.name,
                "description": e.description,
                "source": e.source,
                "folder": e.path.parent.name,
            }
            for e in entries
        ],
        "count": len(entries),
        "hint": "Call load_skill with a name before multi-step edits; try verify-work before claiming done.",
    }


def tool_load_skill(workspace: Path, name: str) -> dict:
    ensure_skills_dirs(workspace)
    body, err = load_skill_body(workspace, name)
    if err:
        return {"success": False, "error": err}
    return {
        "success": True,
        "name": name.strip(),
        "content": body,
        "hint": "Follow this skill for the rest of the turn; do not skip verify steps.",
    }


def _plan_path(workspace: Path) -> Path:
    return workspace.resolve() / PLAN_REL


_PLAN_TEXT_KEYS = (
    "text",
    "content",
    "body",
    "plan",
    "markdown",
    "checklist",
    "steps",
    "items",
)


def coalesce_plan_text(args: dict) -> str:
    """Models often send content/body/plan instead of the required text field."""
    for key in _PLAN_TEXT_KEYS:
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val
    return str(args.get("text", "") or "")


def normalize_update_plan_args(args: dict) -> tuple[str, str]:
    """Return (action, text) for update_plan after local healing."""
    raw_action = str(args.get("action", "") or "").strip().lower()
    text = coalesce_plan_text(args)
    if raw_action in ("read", "set", "append", "clear"):
        action = raw_action
    elif text.strip():
        action = "set"
    else:
        action = "read"
    return action, text


def tool_update_plan(workspace: Path, action: str, *, text: str = "") -> dict:
    path = _plan_path(workspace)
    path.parent.mkdir(parents=True, exist_ok=True)
    action = (action or "read").strip().lower()
    if action == "read":
        if not path.is_file():
            return {
                "success": True,
                "content": "",
                "path": PLAN_REL,
                "hint": "No plan yet — use action set or append with markdown checklist.",
            }
        content = path.read_text(encoding="utf-8", errors="replace")
        return {"success": True, "content": content, "path": PLAN_REL}
    if action == "clear":
        path.write_text("", encoding="utf-8")
        return {"success": True, "path": PLAN_REL, "cleared": True}
    if action in ("set", "append"):
        chunk = text or ""
        if not chunk.strip():
            return {"success": False, "error": "text is required for set/append"}
        if action == "set":
            path.write_text(chunk.strip() + "\n", encoding="utf-8")
        else:
            existing = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
            merged = (existing.rstrip() + "\n\n" + chunk.strip() + "\n").strip() + "\n"
            if len(merged) > MAX_PLAN_CHARS:
                return {"success": False, "error": "plan would exceed size limit"}
            path.write_text(merged, encoding="utf-8")
        return {
            "success": True,
            "path": PLAN_REL,
            "action": action,
            "hint": "Keep plan in sync as steps complete; user sees updates in .local-agent/plan.md",
        }
    return {"success": False, "error": f"Unknown action {action!r}; use read|set|append|clear"}