# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Block destructive write_file overwrites from partial model output."""

from __future__ import annotations

import json
import re
from collections.abc import Collection
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import config
from security.protected_paths import normalize_rel_path
from security.workspace_guard import resolve_in_workspace

WRITE_FILE_SHRINK_MIN_BYTES = 2048
WRITE_FILE_SHRINK_RATIO = 0.5

_PATH_IN_TOOL_JSON = re.compile(r'"path"\s*:\s*"((?:[^"\\]|\\.)*)"')


def peek_write_file_path(raw_arguments_json: str) -> str | None:
    """Best-effort path extract from partial or complete write_file JSON."""
    raw = raw_arguments_json or ""
    m = _PATH_IN_TOOL_JSON.search(raw)
    if not m:
        return None
    try:
        return json.loads(f'"{m.group(1)}"')
    except json.JSONDecodeError:
        return m.group(1).replace("\\/", "/").replace('\\"', '"')


def write_file_stream_hint(workspace: Path | None, raw_arguments_json: str) -> str | None:
    """Early streaming warning before the full tool JSON finishes."""
    if workspace is None or config.WRITE_FILE_EXISTING_STREAM_WARN_BYTES <= 0:
        return None
    rel = peek_write_file_path(raw_arguments_json)
    if not rel:
        return None
    try:
        target = resolve_in_workspace(workspace, rel)
    except (OSError, ValueError):
        return None
    if not target.is_file():
        return None
    try:
        size = target.stat().st_size
    except OSError:
        return None
    if size < config.WRITE_FILE_EXISTING_STREAM_WARN_BYTES:
        return None
    kb = max(1, size // 1024)
    return (
        f"write_file → {rel} ({kb}KB on disk) — whole-file JSON is slow and often truncates "
        "on local models. Esc to stop; prefer edit_file in small steps."
    )


_CONTENT_KEY = re.compile(r'"content"\s*:\s*"')
_APPEND_KEY = re.compile(r'"append"\s*:\s*(?:true|"true")', re.I)
_JSON_STRING_BODY = re.compile(r'(?:[^"\\]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*')


@dataclass(frozen=True)
class SalvagedWrite:
    path: str
    content: str
    append: bool
    complete: bool  # content string was closed; only the JSON after it was cut off


def salvage_truncated_write(raw_arguments_json: str) -> SalvagedWrite | None:
    """Recover path and content from write_file JSON cut off by the reply limit.

    Unfinished content is cut back to its last full line so the model can continue cleanly.
    """
    raw = raw_arguments_json or ""
    try:
        json.loads(raw)
        return None
    except json.JSONDecodeError:
        pass
    path = peek_write_file_path(raw)
    key = _CONTENT_KEY.search(raw)
    if not path or key is None:
        return None
    body = _JSON_STRING_BODY.match(raw, key.end())
    rest = raw[body.end() :]
    complete = rest.startswith('"')
    if not complete and len(rest) > 5:
        return None  # malformed, not merely cut off
    try:
        content = json.loads(f'"{body.group(0)}"', strict=False)
    except json.JSONDecodeError:
        return None
    if not complete:
        content = content[: content.rfind("\n") + 1]
    if not content.strip():
        return None
    outside = raw[: key.start()] + (rest if complete else "")
    return SalvagedWrite(path, content, bool(_APPEND_KEY.search(outside)), complete)


def salvage_truncated_write_call(
    workspace: Path, message: Any, incomplete_paths: Collection[str] = ()
) -> tuple[str, SalvagedWrite] | None:
    """Make a cut-off write_file call valid in place; returns (call id, salvage).

    Never turns a partial reply into an overwrite: an existing file is only appended to.
    """
    calls = getattr(message, "tool_calls", None) or []
    if not calls or calls[-1].function.name != "write_file":
        return None  # only the last call can be cut off
    call = calls[-1]
    got = salvage_truncated_write(call.function.arguments or "")
    if got is None:
        return None
    try:
        target = resolve_in_workspace(workspace, got.path)
        existing = (
            target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""
        )
    except (OSError, ValueError):
        return None
    append = got.append
    if existing and not append and not got.complete:
        # Continuing an unfinished file, unless the reply starts the file over.
        restarted = got.content.lstrip().split("\n", 1)[0] == existing.lstrip().split("\n", 1)[0]
        if write_path_key(got.path) not in incomplete_paths or restarted:
            return None
        append = True
    args: dict[str, Any] = {"path": got.path}
    if append:
        args["append"] = True
    args["content"] = got.content
    call.function.arguments = json.dumps(args, ensure_ascii=False)
    return call.id, replace(got, append=append)


def write_path_key(path: str) -> str:
    return normalize_rel_path(path).lower()


def drop_repeated_lines(existing: str, addition: str, max_lines: int = 40) -> str:
    """Drop leading lines of a continuation that repeat the end of the file."""
    old = existing.rstrip("\n").split("\n")
    new = addition.split("\n")
    for n in range(min(len(old), len(new), max_lines), 0, -1):
        # A short repeat such as a lone "}" can be intended.
        if old[-n:] == new[:n] and len("".join(new[:n]).strip()) >= 20:
            return "\n".join(new[n:])
    return addition


def write_file_continue_hint(path: str, content: str) -> str:
    tail = "\n".join(content.rstrip("\n").split("\n")[-5:])
    return (
        f"Your reply hit the length limit, so {path} is saved but INCOMPLETE. "
        f"Continue with write_file(path={path!r}, append=true, content=<only what comes next>). "
        "Do not resend what is already saved. The file now ends with:\n" + tail[-600:]
    )


def write_file_truncated_recovery_hint(
    path: str | None = None, workspace: Path | None = None
) -> str:
    if path and workspace is not None:
        try:
            exists = resolve_in_workspace(workspace, path).is_file()
        except (OSError, ValueError):
            exists = True
        if not exists:
            return (
                f"{path} does not exist yet: write_file a short first part, then add one "
                "section per call with write_file append=true."
            )
    where = f" for {path}" if path else ""
    return (
        f"read_file with line_numbers, then edit_file{where}; avoid another whole-file "
        "write_file. For a long block use edit_file with old_string = its first line and "
        "end_string = its last line. To move a block into its own file, create that file first."
    )


def _lines_moved_elsewhere(workspace: Path, target: Path, existing: str, content: str) -> bool:
    from core.block_edit import removed_lines_exist_elsewhere

    kept = {line.strip() for line in content.splitlines()}
    gone = {line for line in existing.splitlines() if line.strip() not in kept}
    return removed_lines_exist_elsewhere(workspace, target, gone)


def _same_ending(existing: str, content: str) -> bool:
    """A cut-off reply loses the end of the file; a deliberate rewrite keeps it."""
    last = [line.strip() for line in existing.splitlines() if line.strip()][-1:]
    new_last = [line.strip() for line in content.splitlines() if line.strip()][-1:]
    return bool(last) and last == new_last


def load_content_from(workspace: Path, args: dict[str, Any]) -> str | None:
    """Fill args["content"] from args["content_from"], a file in the project. Error text or None.

    Lets the model add a draft or move code between files without retyping it: retyping
    hundreds of lines takes a local model many minutes and adds mistakes.
    """
    src = str(args.pop("content_from", "") or "").strip()
    if not src:
        return None
    from security.protected_paths import protected_path_reason_resolved
    from security.workspace_guard import is_token_file

    reason = protected_path_reason_resolved(workspace, src)
    if reason:
        return f"content_from refused: {reason}"
    try:
        source = resolve_in_workspace(workspace, src)
    except (OSError, ValueError, PermissionError) as exc:
        return f"content_from refused: {exc}"
    if is_token_file(source):
        return f"content_from refused: {src} holds credentials."
    if not source.is_file():
        return f"content_from: {src} is not a file."
    try:
        text = source.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return f"content_from: cannot read {src} as text ({exc})."
    if not text.strip():
        return f"content_from: {src} is empty."
    prefix = str(args.get("content") or "")
    args["content"] = prefix + ("\n" if prefix and not prefix.endswith("\n") else "") + text
    return None


def write_file_whole_file_risk(
    workspace: Path, rel_path: str, content: str
) -> str | None:
    """Block write_file when replacing a large file with clearly incomplete content."""
    min_bytes = config.WRITE_FILE_EXISTING_DISCOURAGE_BYTES
    if min_bytes <= 0:
        return None
    try:
        target = resolve_in_workspace(workspace, rel_path)
    except (OSError, ValueError):
        return None
    if not target.is_file():
        return None
    try:
        existing = target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    old_len = len(existing)
    if old_len < min_bytes:
        return None
    new_len = len(content or "")
    ratio = config.WRITE_FILE_EXISTING_MIN_CONTENT_RATIO
    if new_len >= old_len * ratio:
        return None
    if (
        _same_ending(existing, content)
        and not _PLACEHOLDER_MARKERS.search(content)
        and _lines_moved_elsewhere(workspace, target, existing, content)
    ):
        return None
    return (
        f"write_file blocked: {rel_path} is ~{old_len} chars on disk but tool JSON has "
        f"~{new_len} chars (likely truncated on local models). "
        "Use edit_file; for a long block pass old_string = its first line and end_string = its "
        "last line. A shorter file is accepted when the removed lines already exist in another "
        "project file (a block moved out)."
    )


_PLACEHOLDER_MARKERS = re.compile(
    r"(?im)"
    r"(?:\.\.\.\s*existing\s+code\s*\.\.\.)|"
    r"(?:\.\.\.\s*unchanged\s*\.\.\.)|"
    r"(?:\.\.\.\s*rest\s+of\s+(?:the\s+)?(?:file|code)\s*\.\.\.)|"
    r"(?:rest\s+of\s+(?:the\s+)?file(?:\s+unchanged)?)|"
    r"(?:^//\s*\.\.\.\s*$)|"
    r"(?:^#\s*\.\.\.\s*$)|"
    r"(?:<!--\s*\.\.\.\s*-->)"
)


def write_file_arguments_unsafe(raw_arguments_json: str, repaired_arguments_json: str) -> str | None:
    """Reject write_file when tool JSON was truncated or repair likely dropped content."""
    raw = (raw_arguments_json or "").strip()
    if not raw:
        return "write_file blocked: empty tool arguments."
    if "_invalid_arguments" in raw or "_invalid_arguments" in (repaired_arguments_json or ""):
        return (
            "write_file blocked: tool arguments were invalid or truncated "
            "(often max_tokens). Use apply_patch or edit_file for partial changes."
        )
    try:
        json.loads(raw)
        return None
    except json.JSONDecodeError:
        pass
    try:
        parsed = json.loads(repaired_arguments_json or "{}")
    except json.JSONDecodeError:
        return (
            "write_file blocked: could not parse write_file arguments after repair. "
            "Output was likely cut off — use apply_patch or edit_file."
        )
    content = parsed.get("content")
    if not isinstance(content, str) or not content.strip():
        return (
            "write_file blocked: repaired arguments have missing or empty content "
            "(likely truncated JSON). Use apply_patch or edit_file."
        )
    return None


def write_file_overwrite_blocked(content: str, existing_text: str) -> str | None:
    """Return error text when write_file must not replace an existing file."""
    if _PLACEHOLDER_MARKERS.search(content or ""):
        return (
            "write_file rejected: content contains placeholder markers "
            "(e.g. '... existing code ...'). Use apply_patch or edit_file for "
            "partial changes, or write_file the complete file with no omissions."
        )
    old_len = len(existing_text or "")
    new_len = len(content or "")
    if old_len > WRITE_FILE_SHRINK_MIN_BYTES and new_len < old_len * WRITE_FILE_SHRINK_RATIO:
        return (
            f"write_file rejected: new content ({new_len} chars) is much smaller than "
            f"the file on disk ({old_len} chars). The model may have truncated output — "
            "use apply_patch, edit_file, or write the full file."
        )
    return None
