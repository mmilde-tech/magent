# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import hashlib
import re
from pathlib import Path, PurePosixPath

from magent.core import intent_signals
from magent.core.project_profile import delivery_requires_index_html
from magent.tools.verification import syntax_check_path

_WEB_SURFACE_SUFFIX = frozenset({".html", ".htm", ".css", ".scss", ".js", ".mjs", ".cjs"})

_PATH_RE = re.compile(
    r"(?:^|[\s`\"'(\[])"
    r"([\w][\w./\\-]*\.(?:css|scss|html?|js|mjs|cjs|jsx|ts|tsx|py|json|toml|ya?ml|md))"
    r"(?:$|[\s`\"')\],:;])",
    re.IGNORECASE | re.MULTILINE,
)

_FIX_INTENT = re.compile(
    r"(?i)\b(fix|repair|correct|resolve|syntax|error|broken|invalid|edit|update)\b"
)

_CLAIMS_FILE_WORK = re.compile(
    r"(?i)\b("
    r"fixed|corrected|updated|applied|removed the error|"
    r"i(?:'ve| have) (?:fixed|updated|corrected|edited)|"
    r"changes (?:have been|were) applied|"
    r"file (?:is )?(?:now )?(?:fixed|correct|valid)|"
    r"here(?:'s| is) the (?:fixed|corrected|updated)"
    r")\b"
)

_FENCE_PATCH = re.compile(r"```[\w]*\n[\s\S]*?^[-+]\s", re.MULTILINE)


def paths_mentioned(text: str, *, workspace: Path | None = None) -> set[str]:
    if not text:
        return set()
    text = intent_signals.without_urls(text)
    found: set[str] = set()
    for m in _PATH_RE.finditer(text):
        raw = m.group(1).replace("\\", "/").lstrip("./")
        if raw.count(".."):
            continue
        if workspace:
            if not (workspace / raw).exists() and "/" not in raw:
                continue
        found.add(raw)
    return found


def user_fix_intent(user_text: str) -> bool:
    return intent_signals.user_fix_intent(user_text) or bool(_FIX_INTENT.search(user_text))


def user_explore_read_intent(user_text: str, workspace: Path | None = None) -> bool:
    """User asked to read/explain the project — mentioning paths in the reply is expected."""
    if not user_text or user_fix_intent(user_text):
        return False
    if intent_signals.user_visual_recreate_intent(user_text):
        return False
    if intent_signals.user_read_only_intent(user_text, workspace):
        return True
    return bool(_HTML_READ_ONLY.search(user_text)) and not bool(_HTML_EDIT_VERB.search(user_text))


def user_visual_qa_intent(user_text: str) -> bool:
    return intent_signals.user_visual_qa_intent(user_text)


def touched_includes_web_surface(paths: set[str] | list[str] | None) -> bool:
    """True when this turn edited files that affect how the static page looks."""
    if not paths:
        return False
    for raw in paths:
        suffix = PurePosixPath(str(raw).replace("\\", "/")).suffix.lower()
        if suffix in _WEB_SURFACE_SUFFIX:
            return True
    return False


def smoke_should_auto_retry(user_text: str) -> bool:
    """True when automatic browser-smoke retry matches what the user asks for."""
    from magent.core.intent_signals import user_wants_smoke_driven_fixes

    return user_wants_smoke_driven_fixes(user_text)


def smoke_vision_skip_blocks_turn(
    vision: dict,
    *,
    skip_non_vlm: bool,
    require_vision_on_web_edit: bool,
    web_surface_touched: bool,
) -> bool:
    """True when a skipped vision review should fail the smoke gate (not just log and continue)."""
    if not vision.get("skipped"):
        return False
    reason = (vision.get("reason") or "").lower()
    non_vlm = "does not support vision" in reason
    if non_vlm:
        if not skip_non_vlm:
            return True
        if require_vision_on_web_edit and web_surface_touched:
            return True
    return False


def assistant_claims_files_changed(text: str) -> bool:
    if not text or len(text) < 8:
        return False
    return bool(_CLAIMS_FILE_WORK.search(text))


def assistant_pasted_patch(text: str) -> bool:
    if not text:
        return False
    if _FENCE_PATCH.search(text):
        return True
    lines = text.splitlines()
    plus = sum(1 for ln in lines if ln.startswith("+") and not ln.startswith("+++"))
    minus = sum(1 for ln in lines if ln.startswith("-") and not ln.startswith("---"))
    return plus + minus >= 4


def work_claim_without_disk_edit(
    user_text: str,
    assistant_text: str,
    *,
    successful_edits: int,
) -> bool:
    if successful_edits > 0:
        return False
    if not user_fix_intent(user_text):
        return False
    if assistant_claims_files_changed(assistant_text) or assistant_pasted_patch(assistant_text):
        return True
    return False


def collect_target_paths(user_text: str, assistant_text: str, workspace: Path) -> set[str]:
    paths = paths_mentioned(user_text, workspace=workspace)
    paths |= paths_mentioned(assistant_text, workspace=workspace)
    existing: set[str] = set()
    for rel in paths:
        if (workspace / rel).is_file():
            existing.add(rel)
    return existing


def failing_targets(workspace: Path, targets: set[str]) -> list[dict]:
    out: list[dict] = []
    for rel in sorted(targets):
        check = syntax_check_path(workspace, rel)
        if check.get("valid") is False:
            out.append(
                {
                    "path": rel,
                    "error": check.get("error") or check.get("errors"),
                    "language": check.get("language"),
                }
            )
    return out


def work_claim_nudge(*, user_text: str, failed_edits: list[dict]) -> str:
    parts = [
        "You described fixing files in chat but no successful write_file/edit_file ran this turn.",
        "Do not paste diffs or code blocks — call edit_file or write_file after read_file, then validate_syntax.",
        "",
    ]
    if failed_edits:
        parts.append("Recent edit failures:")
        for item in failed_edits[-3:]:
            parts.append(f"• {item.get('path')}: {item.get('error', 'failed')}")
        parts.append("")
    mentioned = paths_mentioned(user_text)
    if mentioned:
        parts.append(f"Target file(s) from the user: {', '.join(sorted(mentioned))}")
    return "\n".join(parts)


_HTML_PAGE = re.compile(
    r"(?i)\b(test page|landing page|html page|the page|web page|home page)\b"
)
_MARKUP_GENERIC = re.compile(
    r"(?i)\b(html|markup|dom|element|elements|tag|tags|node|content|structure|layout|"
    r"component|widget|block|snippet|template|frontend|ui|visible|screen)\b"
)
_WEB_STYLE_SUFFIX = frozenset({".css", ".scss", ".js", ".mjs", ".cjs"})
_DELIVERY_TRACK_SUFFIX = frozenset(
    {".html", ".htm", ".css", ".scss", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"}
)
_FILE_LOOSE = re.compile(
    r"(?i)\b([\w][\w./\\-]*\.(?:css|scss|js|mjs|cjs|jsx|ts|tsx|html?))\b"
)
_HTML_EDIT_VERB = re.compile(
    r"(?i)\b(add|remove|delete|change|update|edit|fix|insert|modify|tweak|move|rename|"
    r"create|build|write|replace|append|prepend|strip|darken|lighten|adjust|tune|improve)\b"
)
_HTML_READ_ONLY = re.compile(
    r"(?i)\b(read|show|explain|describe|list|what|how|why|diff|compare|inspect|review|"
    r"summarize|understand)\b"
)
_HTML_FILE_LOOSE = re.compile(r"(?i)\b([\w][\w./\\-]*\.(?:html|htm))\b")
_BACKUP_PATH_CITE = re.compile(r"(?i)\bbackups/[0-9a-f]{8,16}/")


def _user_text_for_markup_intent(user_text: str) -> str:
    """Remove filename tokens like index.html so 'html' in paths does not count as markup intent."""
    scrub = user_text
    for rel in html_paths_referenced_in_user_message(user_text):
        scrub = re.sub(re.escape(rel), " ", scrub, flags=re.I)
    for m in _HTML_FILE_LOOSE.finditer(user_text):
        scrub = scrub.replace(m.group(1), " ")
    return scrub


def user_named_file_paths(user_text: str, workspace: Path) -> set[str]:
    """Existing workspace files the user referenced by path (any tracked extension)."""
    if not user_text:
        return set()
    found: set[str] = set()
    found |= paths_mentioned(user_text, workspace=workspace)
    for m in _FILE_LOOSE.finditer(user_text):
        raw = m.group(1).replace("\\", "/").lstrip("./")
        if ".." in raw:
            continue
        if PurePosixPath(raw).suffix.lower() not in _DELIVERY_TRACK_SUFFIX:
            continue
        if (workspace / raw).is_file():
            found.add(raw)
    return {p.replace("\\", "/") for p in found}


def user_expects_named_file_edits(user_text: str, workspace: Path) -> bool:
    """Edit intent on concrete paths the user named (.html, .css, .js, …)."""
    if not user_text:
        return False
    if intent_signals.user_read_only_intent(user_text, workspace):
        return False
    if not intent_signals.user_has_edit_intent(user_text, workspace):
        return False
    return bool(user_named_file_paths(user_text, workspace))


def html_paths_referenced_in_user_message(user_text: str) -> set[str]:
    """Every .html/.htm path the user typed (workspace-relative, deduped)."""
    if not user_text:
        return set()
    user_text = intent_signals.without_urls(user_text)
    found: set[str] = set()
    found |= paths_mentioned(user_text)
    for m in _HTML_FILE_LOOSE.finditer(user_text):
        raw = m.group(1).replace("\\", "/").lstrip("./")
        if ".." in raw:
            continue
        if PurePosixPath(raw).suffix.lower() in (".html", ".htm"):
            found.add(raw)
    return found


def user_expects_entry_html_edit(user_text: str) -> bool:
    """Default entry page (index.html) when the task sounds like markup, not a component list."""
    if intent_signals.user_expects_entry_page_delivery(user_text):
        return True
    if not user_text:
        return False
    named = html_paths_referenced_in_user_message(user_text)
    if named and not any(Path(p).name.lower() == "index.html" for p in named):
        return False
    if _HTML_PAGE.search(user_text):
        return True
    scrub = _user_text_for_markup_intent(user_text)
    if _HTML_EDIT_VERB.search(user_text) and _MARKUP_GENERIC.search(scrub):
        return True
    return bool(
        _HTML_EDIT_VERB.search(user_text)
        and any(Path(p).name.lower() == "index.html" for p in named)
    )


def user_expects_html_file_edits(user_text: str, workspace: Path | None = None) -> bool:
    """True when the user likely wants a live .html file changed (not read-only QA)."""
    if intent_signals.user_read_only_intent(user_text, workspace):
        return False
    if workspace is not None:
        if intent_signals.user_expects_html_delivery(user_text, workspace):
            return True
    elif intent_signals.user_expects_html_delivery(user_text):
        return True
    if not user_text:
        return False
    scrub = _user_text_for_markup_intent(user_text)
    if _HTML_READ_ONLY.search(user_text) and not _HTML_EDIT_VERB.search(user_text):
        if not _MARKUP_GENERIC.search(scrub) and not user_expects_entry_html_edit(user_text):
            return False
    if _HTML_EDIT_VERB.search(user_text) and html_paths_referenced_in_user_message(user_text):
        return True
    if user_expects_entry_html_edit(user_text):
        return True
    return bool(_HTML_EDIT_VERB.search(user_text) and _MARKUP_GENERIC.search(scrub))


def assistant_cites_backup_snapshot(assistant_text: str) -> bool:
    return bool(_BACKUP_PATH_CITE.search(assistant_text or ""))


def file_sha256(workspace: Path, rel: str) -> str | None:
    try:
        data = (workspace / rel).read_bytes()
    except OSError:
        return None
    return hashlib.sha256(data).hexdigest()


def snapshot_file_digests_for_delivery(workspace: Path, user_text: str) -> dict[str, str]:
    """Baselines: every user-named trackable file on disk + entry index.html when markup task."""
    digests: dict[str, str] = {}
    for rel in sorted(user_named_file_paths(user_text, workspace)):
        digest = file_sha256(workspace, rel)
        if digest:
            digests[rel] = digest
    index_rel = "index.html"
    if (workspace / index_rel).is_file() and user_expects_entry_html_edit(user_text):
        if index_rel not in digests:
            digest = file_sha256(workspace, index_rel)
            if digest:
                digests[index_rel] = digest
    return digests


def snapshot_html_digests_for_delivery(workspace: Path, user_text: str) -> dict[str, str]:
    """Back-compat alias."""
    return snapshot_file_digests_for_delivery(workspace, user_text)


def _touched_norm(paths: set[str]) -> set[str]:
    return {p.replace("\\", "/") for p in paths}


def _touch_matches(rel: str, touched: set[str]) -> bool:
    rel = rel.replace("\\", "/")
    low = {p.lower() for p in touched}
    return rel in touched or rel.lower() in low


def delivery_gate_issues(
    *,
    user_text: str,
    assistant_text: str,
    touched_paths: set[str],
    workspace: Path,
    html_digests_before: dict[str, str] | None = None,
    file_digests_before: dict[str, str] | None = None,
) -> list[str]:
    """Catch 'success' when the live page file was not actually updated (paths + bytes, not UI presets)."""
    issues: list[str] = []
    index_rel = "index.html"
    index_path = workspace / index_rel
    digests_before = file_digests_before or html_digests_before or {}

    if assistant_cites_backup_snapshot(assistant_text):
        issues.append(
            "Summary cites backups/… — that is mAgent's snapshot store, not the live file. "
            "edit_file/write_file must use the live path under the workspace root."
        )

    norm_touched = _touched_norm(touched_paths)
    needs_entry = user_expects_entry_html_edit(user_text)
    needs_named_html = user_expects_html_file_edits(user_text, workspace)
    needs_named_files = user_expects_named_file_edits(user_text, workspace)

    if (needs_named_html or needs_named_files) and norm_touched:
        named = user_named_file_paths(user_text, workspace)
        if needs_named_html:
            named |= {
                p.replace("\\", "/")
                for p in html_paths_referenced_in_user_message(user_text)
                if (workspace / p).is_file()
            }
        for norm in sorted(named):
            if _touch_matches(norm, norm_touched):
                continue
            issues.append(
                f"User named {norm} but it was not edited this turn — "
                f"touched: {', '.join(sorted(norm_touched))}. "
                f"Use edit_file/write_file on {norm}, not other paths or backup snapshots."
            )

    named_html = html_paths_referenced_in_user_message(user_text)
    requires_index = needs_entry or (
        intent_signals.user_has_edit_intent(user_text or "", workspace)
        and any(Path(p).name.lower() == "index.html" for p in named_html)
    )
    if requires_index and not delivery_requires_index_html(
        workspace, requires_entry=True, user_text=user_text
    ):
        requires_index = False
    if requires_index and norm_touched and not _touch_matches(index_rel, norm_touched):
        only_assets = all(Path(p).suffix.lower() in _WEB_STYLE_SUFFIX for p in norm_touched)
        any_html_touched = any(Path(p).suffix.lower() in (".html", ".htm") for p in norm_touched)
        if only_assets or (norm_touched and not any_html_touched):
            if index_path.is_file():
                issues.append(
                    f"Markup/page task but {index_rel} was not edited — "
                    f"only {', '.join(sorted(norm_touched))}. Update the live .html that owns the structure."
                )
            else:
                issues.append(
                    f"Page task requires {index_rel} but it is missing — "
                    f"only {', '.join(sorted(norm_touched))} changed. "
                    f"Create {index_rel} with write_file (link css/js), then validate_syntax."
                )

    for norm in intent_signals.user_requests_missing_html_path(
        user_text, workspace, norm_touched
    ):
        issues.append(
            f"User asked to create or edit {norm} but it is still missing — "
            f"use write_file on {norm}, not only assets."
        )

    for rel, before in digests_before.items():
        if not _touch_matches(rel, norm_touched):
            continue
        after = file_sha256(workspace, rel)
        if after and after == before:
            issues.append(
                f"{rel} shows as edited but file bytes are unchanged — "
                "fix edit_file old_string from read_file or edit the correct path."
            )
    return issues


# Back-compat alias for tests / callers
def user_expects_index_html_edit(user_text: str) -> bool:
    return user_expects_entry_html_edit(user_text)


def delivery_gate_nudge(issues: list[str]) -> str:
    parts = [
        "Delivery gate: the task is not done on the live project files yet.",
        "Do not claim success until the correct path on disk matches the user request.",
        "",
    ]
    for item in issues:
        parts.append(f"• {item}")
    parts.append("")
    parts.append(
        "Missing index.html → write_file index.html (full page, link css/js). "
        "Existing index.html → read_file → edit_file with exact old_string → validate_syntax / run_web_smoke."
    )
    return "\n".join(parts)


def target_file_nudge(failures: list[dict]) -> str:
    parts = [
        "These files still fail syntax validation on disk. You must fix them with tools, not chat-only diffs:",
        "",
    ]
    for item in failures:
        err = item.get("error")
        if isinstance(err, list):
            err = "; ".join(str(x) for x in err[:4])
        parts.append(f"• {item.get('path')}: {err}")
    parts.append("")
    parts.append("read_file → edit_file (exact old_string from disk) → validate_syntax until valid=true.")
    return "\n".join(parts)
