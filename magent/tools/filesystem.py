# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import fnmatch
import os
import re
import shutil
import tempfile
from collections.abc import Collection
from pathlib import Path
from typing import Any

from magent import config
from magent.config import PermissionMode
from magent.security.backups import BackupStore
from magent.security.permissions import can_write
from magent.security.protected_paths import (
    protected_path_reason,
    protected_path_reason_resolved,
)
from magent.security.workspace_guard import (
    is_readable_path,
    read_path_label,
    resolve_for_read,
    resolve_in_workspace,
)
from magent.tools.text_encoding import (
    DecodedText,
    TextReadFailure,
    read_workspace_text_file,
)

MAX_READ_BYTES = 512_000
MAX_LIST_ENTRIES = 200
MAX_COPY_FILES = 200
_COPY_SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".local-agent",
    ".pytest_cache",
    ".ruff_cache",
}


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _detect_newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def _atomic_write_text(
    path: Path,
    text: str,
    *,
    newline: str,
    encoding: str = "utf-8",
    write_bom: bool = False,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    prev_mode = None
    if path.is_file():
        try:
            prev_mode = path.stat().st_mode
        except OSError:
            pass
    payload = text.replace("\n", newline) if newline == "\r\n" else text
    fd, tmp = tempfile.mkstemp(
        prefix=".magent_", suffix=path.suffix, dir=str(path.parent)
    )
    enc = "utf-8" if encoding == "utf-8-sig" else encoding
    try:
        with os.fdopen(fd, "wb") as handle:
            body = payload.encode(enc)
            if write_bom or encoding == "utf-8-sig":
                handle.write(b"\xef\xbb\xbf")
            handle.write(body)
        os.replace(tmp, path)
        if prev_mode is not None:
            try:
                os.chmod(path, prev_mode)
            except OSError:
                pass
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _edit_context_hint(full_text: str, old_string: str, *, max_lines: int = 8) -> str:
    """Snippet for the model when old_string is missing."""
    lines = full_text.splitlines()
    preview = old_string.strip().splitlines()
    needle = preview[0].strip()[:60] if preview else ""
    best = 0
    if needle:
        for i, line in enumerate(lines):
            if needle in line:
                best = i + 1
                break
    start = max(0, best - 1 - max_lines // 2)
    chunk = lines[start : start + max_lines]
    numbered = [f"{start + i + 1}: {ln}" for i, ln in enumerate(chunk)]
    return "\n".join(numbered) if numbered else "(empty file)"


def _rstrip_lines(text: str) -> str:
    return "\n".join(line.rstrip() for line in text.split("\n"))


def _strip_line(line: str) -> str:
    return line.strip()


def _count_relaxed_matches(text_n: str, old_n: str) -> list[tuple[int, int]]:
    old_lines = old_n.split("\n")
    file_lines = text_n.split("\n")
    matches: list[tuple[int, int]] = []
    if not old_lines:
        return matches
    width = len(old_lines)
    if width == 1:
        target = _strip_line(old_lines[0])
        if not target:
            return matches
        collapsed = re.sub(r"\s+", " ", target)
        for i, line in enumerate(file_lines):
            if _strip_line(line) == target or re.sub(r"\s+", " ", line.strip()) == collapsed:
                matches.append((i, i + 1))
        return matches
    stripped_old = [_strip_line(ln) for ln in old_lines]
    for start in range(0, len(file_lines) - width + 1):
        window = [_strip_line(ln) for ln in file_lines[start : start + width]]
        if window == stripped_old:
            matches.append((start, start + width))
    return matches


def _find_relaxed_block(text_n: str, old_n: str) -> tuple[int, int] | None:
    """Find a multi-line block where stripped lines match (local LLM whitespace drift)."""
    matches = _count_relaxed_matches(text_n, old_n)
    if len(matches) == 1:
        return matches[0]
    return None


def _reindent_new_block(file_lines: list[str], start: int, old_n: str, new_n: str) -> list[str]:
    old_lines = old_n.split("\n")
    new_lines = new_n.split("\n")
    base_file = re.match(r"^(\s*)", file_lines[start]).group(1) if start < len(file_lines) else ""
    base_old = re.match(r"^(\s*)", old_lines[0]).group(1) if old_lines else ""
    out: list[str] = []
    for i, nl in enumerate(new_lines):
        stripped = nl.strip()
        if not stripped:
            out.append(base_file.rstrip())
            continue
        rel = len(re.match(r"^(\s*)", nl).group(1)) - len(base_old)
        indent = base_file + (" " * max(0, rel))
        out.append(indent + stripped)
    return out


def _relaxed_allowed_for_path(path: str) -> bool:
    if not config.EDIT_RELAXED_INDENT_SAFE:
        return True
    ext = Path(path).suffix.lower()
    return ext not in (".py", ".yaml", ".yml", ".pyi")


def _apply_relaxed_replace(
    text_n: str, old_n: str, new_n: str, *, path: str = ""
) -> tuple[str, str] | None:
    if path and not _relaxed_allowed_for_path(path):
        return None
    matches = _count_relaxed_matches(text_n, old_n)
    if len(matches) > 1:
        return None
    if len(matches) != 1:
        return None
    span = matches[0]
    start, end = span
    lines = text_n.split("\n")
    new_lines = new_n.split("\n")
    if len(new_lines) == 1 and len(old_n.split("\n")) == 1:
        indent = re.match(r"^\s*", lines[start]).group(0)
        replacement = indent + new_lines[0].strip() if new_lines[0].strip() else indent
        updated_lines = lines[:start] + [replacement] + lines[end:]
    else:
        adjusted = _reindent_new_block(lines, start, old_n, new_n)
        updated_lines = lines[:start] + adjusted + lines[end:]
    return "\n".join(updated_lines), "relaxed_whitespace"


_FULL_DOC_PREFIXES = ("<!doctype", "<html", "<?xml")


def looks_like_full_file_rewrite(old: str, new: str, file_text: str) -> bool:
    """True when the model is replacing most/all of a file via edit_file."""
    new_s = new.strip()
    if len(new_s) < 40:
        return False
    flen = max(len(file_text), 1)
    if len(old) >= int(0.65 * flen) and len(new_s) >= int(0.4 * flen):
        return True
    head = new_s[:80].lower()
    if any(head.startswith(p) for p in _FULL_DOC_PREFIXES) and len(new_s) >= min(
        400, int(0.5 * flen)
    ):
        return True
    return False


def expand_copy_globs(raw: str) -> list[str]:
    """Split comma-separated globs and expand one-level braces: *.{html,css} → *.html, *.css."""
    text = (raw or "").strip()
    if not text:
        return []
    parts: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text:
        if ch == "{":
            depth += 1
            buf.append(ch)
        elif ch == "}":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "," and depth == 0:
            piece = "".join(buf).strip()
            if piece:
                parts.append(piece)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    out: list[str] = []
    brace = re.compile(r"\{([^{}]+)\}")
    for pat in parts:
        m = brace.search(pat)
        if not m:
            out.append(pat)
            continue
        for alt in m.group(1).split(","):
            alt = alt.strip()
            if alt:
                out.append(pat[: m.start()] + alt + pat[m.end() :])
    return out


def _matches_copy_glob(rel_posix: str, name: str, patterns: list[str]) -> bool:
    if not patterns:
        return True
    posix = rel_posix.replace("\\", "/")
    for pat in patterns:
        if fnmatch.fnmatch(name, pat) or fnmatch.fnmatch(posix, pat):
            return True
        try:
            if Path(posix).match(pat):
                return True
        except (ValueError, OSError):
            pass
    return False


def _ok(
    data: dict,
    *,
    repair_path: str | None = None,
    repair_text: str | None = None,
) -> dict:
    if repair_path and repair_text is not None:
        from magent.core.edit_repair_hints import repair_pattern_hints

        hints = repair_pattern_hints(repair_path, repair_text)
        if hints:
            data = {**data, "repair_hints": hints}
    return {"success": True, **data}


def _err(message: str, **extra) -> dict:
    return {"success": False, "error": message, **extra}


def _read_text_or_err(target: Path) -> DecodedText | dict:
    decoded = read_workspace_text_file(target)
    if isinstance(decoded, TextReadFailure):
        out = _err(decoded.reason)
        if decoded.binary:
            out["binary"] = True
        return out
    return decoded


def tool_list_directory(
    workspace: Path,
    path: str = ".",
    permission: PermissionMode = PermissionMode.EDIT,
    *,
    read_grants: Collection[Path] = (),
) -> dict:
    try:
        root = resolve_for_read(workspace, path, read_grants)
    except PermissionError as e:
        return _err(str(e))
    if not root.is_dir():
        return _err(f"Not a directory: {root}")
    entries: list[dict] = []
    ws_root = workspace.resolve()
    inside = root.is_relative_to(ws_root)
    try:
        for i, child in enumerate(sorted(root.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))):
            if i >= MAX_LIST_ENTRIES:
                entries.append({"name": "...", "type": "truncated", "note": f"listing capped at {MAX_LIST_ENTRIES}"})
                break
            rel = os.path.relpath(child, ws_root) if inside else child.as_posix()
            entries.append(
                {
                    "name": child.name,
                    "path": rel,
                    "type": "directory" if child.is_dir() else "file",
                }
            )
    except OSError as e:
        return _err(str(e))
    return _ok({"path": str(root), "entries": entries, "count": len(entries)})


def tool_find_files(
    workspace: Path,
    query: str,
    path: str = ".",
    *,
    limit: int = 40,
    read_grants: Collection[Path] = (),
) -> dict:
    """Find workspace files by basename substring or glob (e.g. *checkout*)."""
    from fnmatch import fnmatch

    q = (query or "").strip()
    if not q:
        return _err("query is required (filename substring or glob).")
    try:
        root = resolve_for_read(workspace, path, read_grants)
    except PermissionError as e:
        return _err(str(e))
    if not root.is_dir():
        return _err(f"Not a directory: {root}")
    cap = max(1, min(int(limit), 80))
    use_glob = any(ch in q for ch in "*?[]")
    hits: list[dict[str, str]] = []
    q_low = q.lower()
    try:
        for fp in sorted(root.rglob("*")):
            if not fp.is_file():
                continue
            rel = read_path_label(workspace, fp.resolve())
            name = fp.name
            if use_glob:
                if not fnmatch(name, q) and not fnmatch(rel.replace("\\", "/"), q):
                    continue
            elif q_low not in name.lower() and q_low not in rel.lower():
                continue
            hits.append({"path": rel, "name": name})
            if len(hits) >= cap:
                break
    except OSError as e:
        return _err(str(e))
    return _ok(
        {
            "query": q,
            "root": read_path_label(workspace, root),
            "matches": hits,
            "count": len(hits),
            "truncated": len(hits) >= cap,
        }
    )


def tool_read_file(
    workspace: Path,
    path: str,
    permission: PermissionMode = PermissionMode.EDIT,
    *,
    start_line: int | None = None,
    end_line: int | None = None,
    line_numbers: bool = True,
    symbol: str = "",
    read_grants: Collection[Path] = (),
) -> dict:
    try:
        target = resolve_for_read(workspace, path, read_grants)
    except PermissionError as e:
        return _err(str(e))
    rel = read_path_label(workspace, target)
    secret_block = protected_path_reason(rel)
    if secret_block and (
        rel.lower().endswith(".env") or rel.split("/")[-1].lower().startswith(".env.")
    ):
        return _err(
            "Refusing to read credentials file (.env). Use environment or a secrets "
            "manager outside the agent."
        )
    if not target.is_file():
        return _err(f"Not a file: {target}")
    try:
        size = target.stat().st_size
        if size > MAX_READ_BYTES and start_line is None and end_line is None:
            return _err(
                f"File too large ({size} bytes). Max {MAX_READ_BYTES}. "
                "Use start_line/end_line to read a slice."
            )
        decoded = _read_text_or_err(target)
        if isinstance(decoded, dict):
            return decoded
        text = decoded.text
    except OSError as e:
        return _err(str(e))
    lines = text.splitlines()
    total_lines = len(lines)
    if symbol.strip() and start_line is None and end_line is None:
        from magent.tools.file_outline import file_symbols, find_symbol

        hit = find_symbol(text, path, symbol)
        if hit is None:
            names = [sym.label() for sym in file_symbols(text, target.suffix)][:80]
            return _err(
                f"No {symbol!r} in {path} ({total_lines} lines)."
                + (" It has (lines, name): " + ", ".join(names) if names else "")
            )
        start_line, end_line = hit.start, hit.end
    s = 1 if start_line is None else max(1, int(start_line))
    e = total_lines if end_line is None else min(total_lines, int(end_line))
    if s > total_lines:
        return _err(f"start_line {s} beyond file end ({total_lines} lines)")
    if e < s:
        return _err(f"end_line {e} must be >= start_line {s}")
    slice_lines = lines[s - 1 : e]
    if line_numbers:
        content = "\n".join(f"{s + i}: {ln}" for i, ln in enumerate(slice_lines))
    else:
        content = "\n".join(slice_lines)
        if e < total_lines or s > 1:
            content += "\n"
    next_start_line: int | None = None
    lines_returned_end = e
    if len(content) > config.TOOL_READ_FILE_MAX_CHARS:
        half = max(1, len(slice_lines) // 2)
        keep = slice_lines[:half]
        next_start_line = min(total_lines, s + half)
        lines_returned_end = s + half - 1
        if line_numbers:
            content = "\n".join(f"{s + i}: {ln}" for i, ln in enumerate(keep))
        else:
            content = "\n".join(keep)
            if half < len(slice_lines):
                content += "\n"
        content += (
            f"\n…[{len(slice_lines) - half} lines omitted — read_file "
            f"start_line={next_start_line} end_line={e}]…"
        )
    complete_file = (
        s == 1
        and lines_returned_end >= total_lines
        and next_start_line is None
        and len(content) <= config.TOOL_READ_FILE_MAX_CHARS
    )
    meta: dict = {
        "path": path,
        "size": size,
        "content": content,
        "total_lines": total_lines,
        "start_line": s,
        "end_line": lines_returned_end,
        "lines_returned": lines_returned_end - s + 1,
        "complete_file_in_this_response": complete_file,
        "line_numbers": line_numbers,
        "encoding": decoded.encoding,
    }
    if decoded.encoding != "utf-8":
        meta["encoding_note"] = (
            f"File is {decoded.encoding}; edit_file/write_file will preserve this encoding on save."
        )
    if not complete_file:
        meta["partial"] = True
    if meta.get("content") and len(meta["content"]) >= config.TOOL_READ_FILE_MAX_CHARS - 32:
        meta["truncated_for_context"] = True
    if next_start_line is not None:
        meta["next_start_line"] = next_start_line
        meta["hint"] = (
            f"Partial read truncated. Continue with read_file(path, "
            f"start_line={next_start_line}, end_line={e})."
        )
    elif s > 1 or e < total_lines:
        meta["hint"] = (
            f"Use read_file with start_line/end_line on {path!r} for a smaller slice."
        )
    return _ok(meta)


def tool_write_file(
    workspace: Path,
    path: str,
    content: str,
    permission: PermissionMode = PermissionMode.EDIT,
    backups: BackupStore | None = None,
    *,
    append: bool = False,
    continuing: bool = False,
) -> dict:
    """Create or overwrite a file; append adds to its end (continuing: after a cut-off write)."""
    if not can_write(permission):
        return _err("Write denied: current permission mode is read-only.")
    blocked = protected_path_reason_resolved(workspace, path)
    if blocked:
        return _err(blocked, path=path)
    try:
        target = resolve_in_workspace(workspace, path)
    except PermissionError as e:
        return _err(str(e))
    rel = path.replace("\\", "/")
    backup_path = None
    created = not target.is_file()
    encoding = "utf-8"
    write_bom = False
    newline = "\n"
    if target.is_file():
        existing = read_workspace_text_file(target)
        if isinstance(existing, TextReadFailure):
            return _err(existing.reason, binary=existing.binary)
        encoding = existing.encoding
        write_bom = existing.had_bom
        from magent.tools.write_file_guard import write_file_overwrite_blocked

        block = write_file_overwrite_blocked(content, "" if append else existing.text)
        if block:
            return _err(block, path=path)
        if append:
            from magent.tools.write_file_guard import drop_repeated_lines

            before = _normalize_newlines(existing.text)
            addition = _normalize_newlines(content)
            if continuing:
                addition = drop_repeated_lines(before, addition)
            if before and not before.endswith("\n"):
                before += "\n"
            content = before + addition
            if "\r\n" in existing.text:
                newline = "\r\n"
    if backups and not created:
        backup_path = backups.backup_before_write(target, rel, "write_file", created=False)
    try:
        _atomic_write_text(
            target, content, newline=newline, encoding=encoding, write_bom=write_bom
        )
        enc = "utf-8" if encoding == "utf-8-sig" else encoding
        written = len(content.encode(enc))
    except OSError as e:
        return _err(str(e))
    if backups and created:
        backups.record_created_file(rel)
    out: dict = {
        "path": path,
        "bytes_written": written,
        "created_or_updated": True,
        "encoding": encoding,
    }
    if append:
        out["appended"] = True
    if backup_path:
        out["backup"] = str(backup_path)
    return _ok(out, repair_path=path, repair_text=content)


def tool_replace_lines(
    workspace: Path,
    path: str,
    start_line: int,
    end_line: int,
    content: str,
    permission: PermissionMode = PermissionMode.EDIT,
    backups: BackupStore | None = None,
    *,
    expected_old: str | None = None,
) -> dict:
    """Replace inclusive 1-based line range with new content (surgical multi-line edit)."""
    if not can_write(permission):
        return {"success": False, "error": "Write denied in read-only mode."}
    try:
        target = resolve_in_workspace(workspace, path)
    except PermissionError as e:
        return _err(str(e))
    reason = protected_path_reason_resolved(workspace, path)
    if reason:
        return _err(reason)
    if not target.is_file():
        return _err(f"File not found: {path}")
    s = max(1, int(start_line))
    e = int(end_line)
    if e < s:
        return _err(f"end_line {e} is before start_line {s}.", path=path)
    decoded = read_workspace_text_file(target)
    if isinstance(decoded, TextReadFailure):
        return _err(decoded.reason, binary=decoded.binary)
    lines = decoded.text.splitlines()
    if s > len(lines):
        return _err(f"start_line {s} past end of file ({len(lines)} lines).", path=path)
    e = min(e, len(lines))
    span = lines[s - 1 : e]
    span_text = "\n".join(span)
    if expected_old is not None:
        from magent.core.edit_string_normalize import loose_match_key

        exp = _normalize_newlines(expected_old).rstrip()
        if exp != span_text.rstrip() and loose_match_key(exp) != loose_match_key(
            span_text.rstrip()
        ):
            preview = span_text[:400] + ("…" if len(span_text) > 400 else "")
            return _err(
                "replace_lines expected_old does not match the file at "
                f"lines {s}–{e}. Re-read with line_numbers and retry.",
                path=path,
                expected_excerpt=preview,
            )
    new_lines = _normalize_newlines(content).splitlines()
    updated_lines = lines[: s - 1] + new_lines + lines[e:]
    updated = "\n".join(updated_lines)
    if decoded.text.endswith("\n"):
        updated += "\n"
    rel = path.replace("\\", "/")
    newline = _detect_newline(decoded.text)
    if backups:
        backups.backup_before_write(target, rel, "replace_lines", created=False)
    try:
        _atomic_write_text(
            target,
            updated,
            newline=newline,
            encoding=decoded.encoding,
            write_bom=decoded.had_bom,
        )
    except OSError as err:
        return _err(str(err))
    return _ok(
        {
            "path": path,
            "start_line": s,
            "end_line": e,
            "lines_replaced": e - s + 1,
            "encoding": decoded.encoding,
        }
    )


def _same_text_error(path: str, text: str, old: str, new: str) -> dict:
    """edit_file that changes nothing: say which of the two reasons it is."""
    if old == new:
        why = "old_string and new_string are identical, so there is nothing to change"
        todo = "Put the changed code in new_string, or go to the next step if no change is needed."
    else:
        line = text.count("\n", 0, max(0, text.find(new))) + 1
        why = f"the file already contains new_string at line {line}"
        todo = "This edit is done. Go to the next step."
    return _err(f"edit_file made no change: {why}. {todo}", path=path, no_op=True)


def _edit_already_applied(text: str, old: str, new: str) -> bool:
    """True for a repeated edit: new_string is on disk and old_string is gone or only inside it.

    An edit that shortens or moves text also finds new_string on disk, so old_string must be
    missing altogether or be part of new_string (text was inserted around it).
    """
    if len(new.strip()) < 12 or old == new or new not in text:
        return False
    return old not in text or (old in new and old not in text.replace(new, ""))


def _match_places(text: str, needle: str, path: str) -> list[dict]:
    """Where an ambiguous old_string matches, with what tells the places apart."""
    from magent.tools.file_outline import file_symbols

    lines = text.split("\n")
    symbols = file_symbols(text, Path(path).suffix)
    places: list[dict] = []
    pos = text.find(needle)
    while pos != -1 and len(places) < 8:
        line = text.count("\n", 0, pos) + 1
        inside = [s for s in symbols if s.start <= line <= s.end]
        place: dict = {"line": line}
        if inside:
            place["in"] = min(inside, key=lambda s: s.end - s.start).name
        if line > 1:
            place["line_above"] = lines[line - 2][:160]
        places.append(place)
        pos = text.find(needle, pos + 1)
    return places


def tool_edit_file(
    workspace: Path,
    path: str,
    old_string: str,
    new_string: str,
    permission: PermissionMode = PermissionMode.EDIT,
    replace_all: bool = False,
    backups: BackupStore | None = None,
    end_string: str = "",
) -> dict:
    if not can_write(permission):
        return _err("Write denied: current permission mode is read-only.")
    blocked = protected_path_reason_resolved(workspace, path)
    if blocked:
        return _err(blocked, path=path)
    try:
        target = resolve_in_workspace(workspace, path)
    except PermissionError as e:
        return _err(str(e))
    if not target.is_file():
        return _err(f"Not a file: {path}")
    rel = path.replace("\\", "/")
    decoded = _read_text_or_err(target)
    if isinstance(decoded, dict):
        return decoded
    text = decoded.text
    if end_string.strip():
        from magent.core.block_edit import expand_block

        block, why = expand_block(_normalize_newlines(text), old_string, end_string)
        if block is None:
            return _err(
                f"{why}. old_string = the block's first line(s), end_string = its last line(s), "
                "both copied from read_file.",
                path=path,
            )
        old_string = block
    file_encoding = decoded.encoding
    write_bom = decoded.had_bom
    newline = _detect_newline(text)
    from magent.core.edit_string_normalize import resolve_edit_quotes_for_match

    text_n = _normalize_newlines(text)
    old_n, new_n, match_mode, stripped_line_numbers = resolve_edit_quotes_for_match(
        text_n, old_string, new_string
    )
    applied_as = "edit_file"

    if not replace_all and _edit_already_applied(text_n, old_n, new_n):
        return _same_text_error(path, text_n, old_n, new_n)

    if old_n not in text_n:
        if config.EDIT_FUZZY_AUTO:
            from magent.core.edit_fuzzy_match import find_closest_blocks, try_fuzzy_auto_replace

            skip_auto = False
            if not config.EDIT_FILE_RELAXED_MATCH:
                near = find_closest_blocks(text_n, old_n, top_n=1, min_score=0.85)
                if near and near[0].score >= 0.85:
                    lines = text_n.split("\n")
                    w = len(old_n.split("\n"))
                    blk = "\n".join(
                        lines[near[0].start_line - 1 : near[0].start_line - 1 + w]
                    )
                    if blk.rstrip() == old_n.rstrip() and blk != old_n:
                        skip_auto = True
            fuzzy = None if skip_auto else try_fuzzy_auto_replace(text_n, old_n, new_n, path=path)
            if fuzzy:
                updated, match = fuzzy
                if updated != text_n:
                    if backups:
                        backups.backup_before_write(target, rel, "edit_file", created=False)
                    try:
                        _atomic_write_text(
                            target,
                            updated,
                            newline=newline,
                            encoding=file_encoding,
                            write_bom=write_bom,
                        )
                    except OSError as e:
                        return _err(str(e))
                    payload = {
                        "path": path,
                        "replacements": 1,
                        "encoding": file_encoding,
                        "match_mode": "fuzzy_auto",
                        "fuzzy_score": match.score,
                        "fuzzy_lines": f"{match.start_line}-{match.end_line}",
                    }
                    if stripped_line_numbers:
                        payload["stripped_line_numbers"] = True
                    return _ok(payload, repair_path=path, repair_text=updated)
        if config.EDIT_FILE_RELAXED_MATCH:
            relaxed = _apply_relaxed_replace(text_n, old_n, new_n, path=path)
            if relaxed:
                updated, match_mode = relaxed
                if updated == text_n:
                    return _same_text_error(path, text_n, old_n, new_n)
                if backups:
                    backups.backup_before_write(target, rel, "edit_file", created=False)
                try:
                    _atomic_write_text(
                        target,
                        updated,
                        newline=newline,
                        encoding=file_encoding,
                        write_bom=write_bom,
                    )
                except OSError as e:
                    return _err(str(e))
                payload = {
                    "path": path,
                    "replacements": 1,
                    "encoding": file_encoding,
                    "match_mode": match_mode,
                }
                if stripped_line_numbers:
                    payload["stripped_line_numbers"] = True
                return _ok(payload, repair_path=path, repair_text=updated)
        if looks_like_full_file_rewrite(old_n, new_n, text_n):
            return _err(
                "old_string not found — this looks like a whole-file replace. "
                "Use write_file with the complete new content instead of edit_file.",
                path=path,
            )
        hint = _edit_context_hint(text_n, old_n)
        fuzzy_extra: dict = {}
        if config.EDIT_FUZZY_HINT:
            from magent.core.edit_fuzzy_match import edit_mismatch_feedback

            fuzzy_extra = edit_mismatch_feedback(text_n, old_n, path=path)
            if fuzzy_extra.get("closest_excerpt"):
                hint = str(fuzzy_extra["closest_excerpt"])
        extra = ""
        if len(old_n) > 800:
            extra = (
                " old_string is very long — for a whole-file change use write_file "
                "with the complete new content instead of edit_file."
            )
        relaxed_note = (
            " (relaxed whitespace matching is on — match line content from read_file.)"
            if config.EDIT_FILE_RELAXED_MATCH
            else ""
        )
        err_body = (
            "old_string not found in file — copy a short unique snippet from "
            f"read_file (do not include the '12: ' line-number prefixes).{extra}{relaxed_note}"
        )
        copy_old = fuzzy_extra.get("copy_this_old_string")
        if copy_old:
            err_body += (
                "\n\nRetry with this exact old_string from disk (no line numbers):\n"
                "---\n"
                + str(copy_old)[:1600]
                + "\n---"
            )
        if fuzzy_extra.get("closest_diff"):
            err_body += "\n\nClosest on disk (unified diff):\n" + str(fuzzy_extra["closest_diff"])[:1600]
        return _err(
            err_body,
            context_excerpt=hint,
            path=path,
            **{k: v for k, v in fuzzy_extra.items() if k not in ("closest_excerpt", "closest_diff")},
        )

    source, needle, replacement = text_n, old_n, new_n
    occurrences = source.count(needle)
    if occurrences == 0:
        return _err("old_string not found after normalization.", path=path)
    if occurrences > 1 and not replace_all:
        places = _match_places(source, needle, path)
        match_lines = [p["line"] for p in places]
        where = ", ".join(str(n) for n in match_lines)
        return _err(
            f"old_string matches {occurrences} places (lines {where}) — pick one in `places` and put "
            "its line_above in front of old_string and new_string, or use replace_all=true.",
            path=path,
            ambiguous=True,
            match_lines=match_lines,
            places=places,
        )
    if replace_all:
        updated = source.replace(needle, replacement)
        count = occurrences
    else:
        updated = source.replace(needle, replacement, 1)
        count = 1
    if updated == source:
        return _same_text_error(path, text_n, old_n, new_n)
    if backups:
        backups.backup_before_write(target, rel, "edit_file", created=False)
    try:
        _atomic_write_text(
            target,
            updated,
            newline=newline,
            encoding=file_encoding,
            write_bom=write_bom,
        )
    except OSError as e:
        return _err(str(e))
    out: dict = {
        "path": path,
        "replacements": count,
        "encoding": file_encoding,
        "match_mode": match_mode,
    }
    if stripped_line_numbers:
        out["stripped_line_numbers"] = True
    if applied_as != "edit_file":
        out["applied_as"] = applied_as
    return _ok(out, repair_path=path, repair_text=updated)


def tool_apply_patch(
    workspace: Path,
    path: str,
    patch: str,
    permission: PermissionMode = PermissionMode.EDIT,
    backups: BackupStore | None = None,
    *,
    read_window: tuple[int, int] | None = None,
) -> dict:
    """Apply unified-diff hunks (@@ lines) to an existing file."""
    if not can_write(permission):
        return _err("Write denied: current permission mode is read-only.")
    blocked = protected_path_reason_resolved(workspace, path)
    if blocked:
        return _err(blocked, path=path)
    try:
        target = resolve_in_workspace(workspace, path)
    except PermissionError as e:
        return _err(str(e))
    if not target.is_file():
        return _err(f"Not a file: {path}")
    rel = path.replace("\\", "/")
    decoded = _read_text_or_err(target)
    if isinstance(decoded, dict):
        return decoded
    text = decoded.text
    file_encoding = decoded.encoding
    write_bom = decoded.had_bom
    newline = _detect_newline(text)
    from magent.tools.patch_apply import _parse_hunks, apply_unified_patch_to_text

    patch = patch or ""
    max_hunks = getattr(config, "APPLY_PATCH_MAX_HUNKS", 6)
    hunks = _parse_hunks(patch)
    if len(hunks) > max_hunks:
        return _err(
            f"Patch has {len(hunks)} hunks (limit {max_hunks}). "
            "Use edit_file, one duplicate block at a time.",
            path=path,
        )

    outcome = apply_unified_patch_to_text(text, patch, read_window=read_window)
    updated, perr = outcome.text, outcome.error
    if perr:
        patch_lines = patch.replace("\r\n", "\n").split("\n")
        anchor = ""
        hint = ""
        for raw in patch_lines:
            if raw.startswith(" ") and len(raw) > 1:
                anchor = raw[1:]
                hint = _edit_context_hint(text, anchor)
                break
            if raw.startswith("-") and len(raw) > 1:
                anchor = raw[1:]
                hint = _edit_context_hint(text, anchor)
                break
        extra: dict = {}
        if config.EDIT_FUZZY_HINT and anchor.strip():
            from magent.core.edit_fuzzy_match import edit_mismatch_feedback

            extra = edit_mismatch_feedback(
                _normalize_newlines(text), _normalize_newlines(anchor), path=path
            )
            if extra.get("closest_excerpt"):
                hint = str(extra["closest_excerpt"])
        body = perr
        if extra.get("closest_diff"):
            body += "\n\nClosest on disk (unified diff):\n" + str(extra["closest_diff"])[:1400]
        return _err(
            body,
            path=path,
            context_excerpt=hint or None,
            **{
                k: v
                for k, v in extra.items()
                if k not in ("closest_excerpt", "closest_diff")
            },
        )
    assert updated is not None
    if _normalize_newlines(updated) == _normalize_newlines(text):
        return _err(
            "apply_patch made no change — patch matches current file.",
            path=path,
            no_op=True,
        )
    if backups:
        backups.backup_before_write(target, rel, "apply_patch", created=False)
    try:
        _atomic_write_text(
            target,
            updated,
            newline=newline,
            encoding=file_encoding,
            write_bom=write_bom,
        )
    except OSError as e:
        return _err(str(e))
    payload: dict = {
        "path": path,
        "applied_as": "apply_patch",
        "encoding": file_encoding,
    }
    if outcome.hunk_matches:
        payload["hunk_matches"] = outcome.hunk_matches
    return _ok(payload, repair_path=path, repair_text=updated)


def tool_rename_file(
    workspace: Path,
    old_path: str,
    new_path: str,
    permission: PermissionMode = PermissionMode.EDIT,
    backups: BackupStore | None = None,
) -> dict:
    if not can_write(permission):
        return _err("Write denied: current permission mode is read-only.")
    try:
        src = resolve_in_workspace(workspace, old_path)
        dst = resolve_in_workspace(workspace, new_path)
    except PermissionError as e:
        return _err(str(e))
    if not src.exists():
        return _err(f"Source not found: {old_path}")
    if dst.exists():
        return _err(f"Destination already exists: {new_path} — pick another name or remove it first.")
    rel_old = old_path.replace("\\", "/")
    if src.is_file() and backups:
        backups.backup_before_write(src, rel_old, "rename_file")
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)
    except OSError as e:
        return _err(str(e))
    return _ok({"from": old_path, "to": new_path, "renamed": True})


def tool_move_file(
    workspace: Path,
    source_path: str,
    destination_path: str,
    permission: PermissionMode = PermissionMode.EDIT,
    backups: BackupStore | None = None,
) -> dict:
    """Move file or directory to a new path (file → dir/file or dir → dir)."""
    if not can_write(permission):
        return _err("Write denied: current permission mode is read-only.")
    try:
        src = resolve_in_workspace(workspace, source_path)
        dst = resolve_in_workspace(workspace, destination_path)
    except PermissionError as e:
        return _err(str(e))
    if not src.exists():
        return _err(f"Source not found: {source_path}")
    if dst.exists() and dst.is_file():
        return _err(f"Destination file already exists: {destination_path}")
    if src.is_file():
        rel = source_path.replace("\\", "/")
        if backups:
            backups.backup_before_write(src, rel, "move_file")
        try:
            if dst.is_dir():
                dst = dst / src.name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
        except OSError as e:
            return _err(str(e))
        rel_to = os.path.relpath(dst, workspace.resolve()).replace("\\", "/")
        return _ok({"from": source_path, "to": rel_to, "moved": True})
    if src.is_dir():
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
        except OSError as e:
            return _err(str(e))
        return _ok({"from": source_path, "to": destination_path, "moved": True})
    return _err("Unsupported source type.")


def tool_copy_file(
    workspace: Path,
    source_path: str,
    destination_path: str,
    permission: PermissionMode = PermissionMode.EDIT,
    backups: BackupStore | None = None,
    *,
    glob: str | None = None,
    overwrite: bool = False,
) -> dict:
    """Byte-copy a file or folder inside the workspace (no content in the LLM)."""
    if not can_write(permission):
        return _err("Write denied: current permission mode is read-only.")
    try:
        src = resolve_in_workspace(workspace, source_path)
        dst = resolve_in_workspace(workspace, destination_path)
    except PermissionError as e:
        return _err(str(e))
    patterns = expand_copy_globs(glob or "")
    if not src.exists():
        return _err(f"Source not found: {source_path}")
    try:
        if src.resolve() == dst.resolve():
            return _err("Source and destination are the same path.")
    except OSError as e:
        return _err(str(e))

    dest_reason = protected_path_reason_resolved(workspace, destination_path)
    if dest_reason:
        return _err(dest_reason)

    copied: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    truncated = False

    def _rel(path: Path) -> str:
        return os.path.relpath(path, workspace.resolve()).replace("\\", "/")

    def _copy_one(from_path: Path, to_path: Path) -> None:
        nonlocal truncated
        if truncated:
            return
        rel_from = _rel(from_path)
        rel_to = _rel(to_path)
        src_block = protected_path_reason(rel_from)
        if src_block:
            skipped.append({"path": rel_from, "reason": "protected"})
            return
        dst_block = protected_path_reason(rel_to)
        if dst_block:
            skipped.append({"path": rel_to, "reason": "protected destination"})
            return
        if to_path.exists() and not overwrite:
            skipped.append({"path": rel_to, "reason": "exists (set overwrite true to replace)"})
            return
        if len(copied) >= MAX_COPY_FILES:
            truncated = True
            return
        try:
            to_path.parent.mkdir(parents=True, exist_ok=True)
            created = not to_path.exists()
            if to_path.is_file() and backups:
                backups.backup_before_write(to_path, rel_to, "copy_file", created=False)
            shutil.copy2(from_path, to_path)
            size = 0
            try:
                size = int(to_path.stat().st_size)
            except OSError:
                pass
            if backups and created:
                backups.record_created_file(rel_to)
            copied.append({"from": rel_from, "to": rel_to, "bytes": size})
        except OSError as e:
            skipped.append({"path": rel_from, "reason": str(e)})

    if src.is_file():
        if patterns:
            return _err("glob applies only when source_path is a directory.")
        target = dst
        if dst.is_dir() or str(destination_path).replace("\\", "/").endswith("/"):
            target = dst / src.name
        _copy_one(src, target)
        if truncated:
            return _err("Copy cap reached before finishing (max 200 files).")
        if not copied and skipped:
            return _err(
                skipped[0].get("reason", "Copy skipped."),
                skipped=skipped,
            )
        return _ok(
            {
                "copied": copied,
                "count": len(copied),
                "skipped": skipped,
                "truncated": False,
            }
        )

    if not src.is_dir():
        return _err("Unsupported source type.")

    dest_root = dst
    dest_root.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest_root.resolve()
    src_resolved = src.resolve()

    for dirpath, dirnames, filenames in os.walk(src):
        current = Path(dirpath)
        try:
            current_res = current.resolve()
        except OSError:
            continue
        try:
            current_res.relative_to(dest_resolved)
            # Skip the destination tree if it sits inside the source walk.
            if dest_resolved != src_resolved and (
                current_res == dest_resolved or dest_resolved in current_res.parents
            ):
                dirnames[:] = []
                continue
        except ValueError:
            pass
        dirnames[:] = [d for d in dirnames if d not in _COPY_SKIP_DIRS]
        rel_dir = os.path.relpath(current, src)
        for name in filenames:
            from_path = current / name
            if not from_path.is_file():
                continue
            rel_from_src = (
                name if rel_dir == "." else str(Path(rel_dir) / name)
            ).replace("\\", "/")
            if not _matches_copy_glob(rel_from_src, name, patterns):
                continue
            to_path = dest_root / rel_from_src
            _copy_one(from_path, to_path)
            if truncated:
                break
        if truncated:
            break

    hint = None
    if not copied:
        hint = (
            "No files copied. Check source_path and glob "
            "(example glob: '*.html,*.css,*.js' or '*.{html,css,js}')."
        )
    payload: dict[str, Any] = {
        "copied": copied,
        "count": len(copied),
        "skipped": skipped,
        "truncated": truncated,
        "from": source_path,
        "to": destination_path,
    }
    if hint:
        payload["hint"] = hint
    if truncated:
        payload["hint"] = (
            f"Stopped after {MAX_COPY_FILES} files. Narrow glob or copy a subfolder."
        )
    return _ok(payload)


def tool_create_directory(
    workspace: Path,
    path: str,
    permission: PermissionMode = PermissionMode.EDIT,
) -> dict:
    if not can_write(permission):
        return _err("Write denied: current permission mode is read-only.")
    try:
        target = resolve_in_workspace(workspace, path)
    except PermissionError as e:
        return _err(str(e))
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return _err(str(e))
    return _ok({"path": path, "created": True})


def tool_delete_file(
    workspace: Path,
    path: str,
    permission: PermissionMode = PermissionMode.EDIT,
    backups: BackupStore | None = None,
) -> dict:
    if not can_write(permission):
        return _err("Write denied: current permission mode is read-only.")
    try:
        target = resolve_in_workspace(workspace, path)
    except PermissionError as e:
        return _err(str(e))
    if not target.is_file():
        return _err(f"Not a file: {path}")
    rel = path.replace("\\", "/")
    if backups:
        backups.backup_before_write(target, rel, "delete_file")
    try:
        target.unlink()
    except OSError as e:
        return _err(str(e))
    return _ok({"path": path, "deleted": True})


def tool_project_tree(
    workspace: Path,
    path: str = ".",
    max_depth: int = 4,
    *,
    read_grants: Collection[Path] = (),
) -> dict:
    try:
        root = resolve_for_read(workspace, path, read_grants)
    except PermissionError as e:
        return _err(str(e))
    if not root.is_dir():
        return _err(f"Not a directory: {path}")
    skip = {".git", "node_modules", ".venv", "venv", "__pycache__", ".local-agent"}
    lines: list[str] = []

    def walk(dir_path: Path, depth: int, prefix: str) -> None:
        if depth > max_depth:
            lines.append(f"{prefix}…")
            return
        try:
            children = sorted(dir_path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except OSError:
            return
        for i, child in enumerate(children):
            if child.is_symlink():
                try:
                    readable = is_readable_path(workspace, child.resolve(), read_grants)
                except OSError:
                    readable = False
                if not readable:
                    lines.append(f"{prefix}├── {child.name} -> (outside workspace)")
                    continue
            if child.name in skip and child.is_dir():
                continue
            last = i == len(children) - 1
            branch = "└── " if last else "├── "
            lines.append(f"{prefix}{branch}{child.name}{'/' if child.is_dir() else ''}")
            if child.is_dir():
                ext = "    " if last else "│   "
                walk(child, depth + 1, prefix + ext)

    lines.append(f"{root.name}/")
    walk(root, 1, "")
    tree = "\n".join(lines[:400])
    return _ok({"path": path, "tree": tree, "truncated": len(lines) > 400})


def tool_search_in_files(
    workspace: Path,
    query: str,
    path: str = ".",
    max_matches: int = 40,
    permission: PermissionMode = PermissionMode.EDIT,
    *,
    regex: bool = False,
    ignore_case: bool = False,
    glob: str | None = None,
    context_lines: int = 0,
    files_only: bool = False,
    hits_per_file: int = 5,
    read_grants: Collection[Path] = (),
) -> dict:
    try:
        root = resolve_for_read(workspace, path, read_grants)
    except PermissionError as e:
        return _err(str(e))
    if not query.strip():
        return _err("Empty search query.")
    pattern = None
    if regex:
        flags = re.IGNORECASE if ignore_case else 0
        try:
            pattern = re.compile(query, flags)
        except re.error as e:
            return _err(f"Invalid regex: {e}")
    elif ignore_case:
        query_cmp = query.lower()
    from magent.tools.path_ignore import (
        load_gitignore_rules,
        rel_posix,
        should_skip_file,
        should_skip_walk_dir,
    )

    matches: list[dict] = []
    ws_root = workspace.resolve()
    if not root.is_relative_to(ws_root):
        # Approved outside folder: apply its own .gitignore, report absolute paths.
        ws_root = root if root.is_dir() else root.parent
    gi_rules = load_gitignore_rules(ws_root)
    ctx_n = max(0, min(int(context_lines), 5))
    per_file = max(1, min(int(hits_per_file), 20))
    glob_pat = (glob or "").strip()
    parent_rel = ""
    try:
        parent_rel = rel_posix(root.resolve(), ws_root)
    except ValueError:
        parent_rel = ""
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = ""
        try:
            rel_dir = rel_posix(Path(dirpath).resolve(), ws_root)
        except ValueError:
            rel_dir = parent_rel
        dirnames[:] = [
            d
            for d in dirnames
            if not (Path(dirpath) / d).is_symlink()
            and not should_skip_walk_dir(d, rel_dir, gi_rules)
        ]
        for name in filenames:
            fp = Path(dirpath) / name
            if fp.is_symlink():
                continue
            try:
                resolved = fp.resolve()
            except OSError:
                continue
            if not is_readable_path(workspace, resolved, read_grants):
                continue
            if fp.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".zip", ".exe", ".dll", ".safetensors"}:
                continue
            rel = os.path.relpath(fp, ws_root).replace("\\", "/")
            if should_skip_file(rel, gi_rules):
                continue
            if glob_pat and not fnmatch.fnmatch(rel, glob_pat) and not fnmatch.fnmatch(
                fp.name, glob_pat
            ):
                continue
            try:
                if fp.stat().st_size > MAX_READ_BYTES:
                    continue
                dec = read_workspace_text_file(fp)
                if isinstance(dec, TextReadFailure):
                    continue
                text = dec.text
            except OSError:
                continue
            if pattern is not None:
                if not pattern.search(text):
                    continue
            elif ignore_case:
                if query_cmp not in text.lower():
                    continue
            elif query not in text:
                continue
            if protected_path_reason(rel):
                continue
            rel = read_path_label(workspace, resolved)
            if files_only:
                matches.append({"path": rel, "lines": []})
                if len(matches) >= max_matches:
                    break
                continue
            split_lines = text.splitlines()
            line_hits = []
            for i, line in enumerate(split_lines, 1):
                matched = (
                    pattern.search(line)
                    if pattern is not None
                    else (
                        query_cmp in line.lower()
                        if ignore_case
                        else query in line
                    )
                )
                if matched:
                    hit: dict[str, Any] = {"line": i, "text": line[:240]}
                    if ctx_n:
                        lo = max(1, i - ctx_n)
                        hi = min(len(split_lines), i + ctx_n)
                        hit["context"] = [
                            {"line": ln, "text": split_lines[ln - 1][:240]}
                            for ln in range(lo, hi + 1)
                        ]
                    line_hits.append(hit)
                if len(line_hits) >= per_file:
                    break
            matches.append({"path": rel, "lines": line_hits})
            if len(matches) >= max_matches:
                break
        if len(matches) >= max_matches:
            break
    if not matches and not regex and "|" in query:
        # Models write a|b and forget regex=true; "no matches" would send them the wrong way.
        retry = tool_search_in_files(
            workspace,
            query,
            path,
            max_matches,
            permission,
            regex=True,
            ignore_case=ignore_case,
            glob=glob,
            context_lines=context_lines,
            files_only=files_only,
            hits_per_file=hits_per_file,
            read_grants=read_grants,
        )
        if retry.get("success") and retry.get("matches"):
            retry["note"] = "Exact text not found, so this searched for any of the |-separated words."
            return retry
    return _ok({"query": query, "matches": matches, "truncated": len(matches) >= max_matches})
