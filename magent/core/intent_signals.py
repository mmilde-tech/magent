# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Language-agnostic intent for trust gates — paths, markup, and i18n cues before English regex."""

from __future__ import annotations

import re
from collections.abc import Collection
from pathlib import Path, PurePosixPath

_PATH_RE = re.compile(
    r"(?:^|[\s`\"'(\[])"
    r"([\w][\w./\\-]*\.(?:css|scss|html?|js|mjs|cjs|jsx|ts|tsx|py|json|toml|ya?ml|md))"
    r"(?:$|[\s`\"')\],:;])",
    re.IGNORECASE | re.MULTILINE,
)

_HTML_FILE_LOOSE = re.compile(r"(?i)\b([\w][\w./\\-]*\.(?:html|htm))\b")

# Structural markup in the user message (any language).
_HTML_SNIPPET = re.compile(
    r"<\s*/?\s*[a-zA-Z][\w:-]*(?:\s|>|/)",
)
_DOM_HINT = re.compile(
    r"(?i)(?:class|id)\s*=\s*[\"'][^\"']+[\"']|#[\w-]{2,}|(?<![\w./\\])\.[a-z][\w-]*",
)

# Supplementary tokens (EN + common EU languages + Cyrillic BG/RU-style edit verbs).
_I18N_EDIT = re.compile(
    r"(?iu)\b("
    r"add|remove|delete|change|update|edit|fix|insert|modify|tweak|style|move|rename|"
    r"create|build|write|replace|append|prepend|strip|darken|lighten|adjust|tune|improve|make|"
    r"hinzu(?:fügen|fugen)|ändere|andere|erstelle|bearbeite|"
    r"agregar|añadir|cambiar|actualizar|crear|modificar|"
    r"ajouter|modifier|créer|supprimer|changer|"
    r"добави|добав|промени|промяна|създай|създаване|поправи|премахни|"
    r"изтри|замени|обнови|редактирай"
    r")\b"
)

_IMAGE_QA = re.compile(
    r"(?iu)\b("
    r"describe\s+(the\s+)?(image|screenshot|picture|photo|screen(shot)?|snap)|"
    r"read\s+(the\s+)?(image|screenshot|picture|photo)|"
    r"what(?:'s|\s+is)\s+(in|on)\s+(the\s+)?(image|screenshot|picture|screen)|"
    r"explain\s+(the\s+)?(image|screenshot|picture)|"
    r"summarize\s+(the\s+)?(image|screenshot)"
    r")"
)

_IMAGE_REFERENCE = re.compile(
    r"(?iu)\b("
    r"use\s+(this\s+)?(image|screenshot|picture|photo)\s+as\s+(a\s+)?(reference|ref(erence)?)|"
    r"(match|replicate|copy|mimic)\s+(the\s+)?(layout|design|ui|style)\s+"
    r"(from|in|of)\s+(the\s+)?(image|screenshot|picture)"
    r")\b"
)
# Build the screen so it looks like the attachment — not a describe-only question.
_VISUAL_RECREATE = re.compile(
    r"(?iu)("
    r"\bre-?create\b|"
    r"\breproduce\b.{0,48}\b(?:page|design|dashboard|ui|layout|screen|mock(?:up)?|interface|look)\b|"
    r"\brebuild\b.{0,48}\b(?:page|design|dashboard|ui|layout|screen|mock(?:up)?|interface)\b|"
    r"\bas\s+close\s+as\s+possible\b|"
    r"\bpixel[-\s]?perfect\b|"
    r"\blook(?:s|ing)?\s+(?:as\s+)?(?:close|like|similar)\b.{0,80}\b"
    r"(?:example|image|screenshot|picture|mock(?:up)?|design|reference|this)\b|"
    r"\b(?:match|replicate|mimic|mirror)\b.{0,80}\b"
    r"(?:layout|design|ui|style|look|dashboard|screenshot|image|example|mock(?:up)?)\b"
    r")"
)
_VISION_SUMMARY_MARKER = "[Vision summary"


def user_message_part(text: str) -> str:
    """User request only — strip vision-bridge summary so VLM prose does not skew intent."""
    if not text:
        return ""
    if _VISION_SUMMARY_MARKER in text:
        return text.split("\n---\n", 1)[0].strip()
    return text.strip()


def user_visual_recreate_intent(user_text: str) -> bool:
    """User wants the page rebuilt to look like an attached example."""
    part = user_message_part(user_text or "")
    if not part:
        return False
    if _IMAGE_QA.search(part) and not _VISUAL_RECREATE.search(part) and not _IMAGE_REFERENCE.search(
        part
    ):
        return False
    if not (_IMAGE_REFERENCE.search(part) or _VISUAL_RECREATE.search(part)):
        return False
    # "fix it, it doesn't match the screenshot" stays a normal bugfix.
    # Rebuilding the whole screen needs a design/layout ask, or an explicit recreate.
    if user_fix_intent(part) and not re.search(
        r"(?iu)\b(re-?create|as\s+close\s+as\s+possible|pixel[-\s]?perfect|look(?:s|ing)?\s+like)\b",
        part,
    ):
        if re.search(r"(?iu)\b(layout|design|dashboard|mock(?:up)?)\b", part):
            return True
        return False
    return True

_PROJECT_READ = re.compile(
    r"(?iu)\b("
    r"read\s+(the\s+)?(whole\s+)?(simple\s+)?(test\s+)?project\b|"
    r"read\s+(through|over)\s+.{0,24}project\b|"
    r"go\s+through\s+(the\s+)?project\b|"
    r"explore\s+(the\s+)?project\b|"
    r"overview\s+of\s+(the\s+)?project\b|"
    r"understand\s+(the\s+)?(codebase|project)\b|"
    r"walk\s+me\s+through\s+(the\s+)?project\b"
    r")"
)

_EDIT_AFTER_REVIEW = re.compile(
    r"(?iu)\b("
    r"clean\s*up|refactor|remove\s+duplicate|dedupe|fix|implement|change|update|"
    r"rewrite|delete|extract|consolidate|simplify"
    r")\b"
)

_I18N_READ = re.compile(
    r"(?iu)\b("
    r"read|show|explain|describe|list|what|how|why|diff|compare|inspect|review|"
    r"summarize|understand|"
    r"erkläre|erklaere|zeige|beschreibe|warum|wieso|"
    r"explica|explicar|mostrar|describir|"
    r"explique|décrire|pourquoi|"
    r"обясни|покажи|опиши|какво|защо|прочети"
    r")\b"
)

_I18N_FIX = re.compile(
    r"(?iu)\b("
    r"fix|repair|correct|resolve|syntax|error|broken|invalid|edit|update|"
    r"reparieren|korrigieren|fehler|"
    r"corregir|arreglar|error|"
    r"corriger|réparer|erreur|"
    r"поправи|грешка|коригирай|ремонт"
    r")\b"
)

_I18N_PAGE = re.compile(
    r"(?iu)\b("
    r"test page|landing page|html page|the page|web page|home page|"
    r"webseite|seite|startseite|"
    r"página|pagina web|"
    r"page d'accueil|"
    r"страниц\w*|уеб\s*страниц\w*|начална\s*страниц\w*"
    r")\b"
)

_I18N_MARKUP = re.compile(
    r"(?iu)\b("
    r"html|markup|dom|element|elements|tag|tags|node|content|structure|layout|"
    r"component|widget|block|snippet|template|frontend|ui|visible|screen|"
    r"разметка|елемент|компонент|макет|интерфейс"
    r")\b"
)

_I18N_VISUAL = re.compile(
    r"(?iu)\b("
    r"smoke|contrast|accessib|a11y|wcag|theme|dark mode|visual|"
    r"color|colour|readable|legib|"
    r"kontrast|farben|dunkelmodus|"
    r"contraste|tema|"
    r"контраст\w*|тема|цвят|цвет|тъмен\s*режим"
    r")\b"
)

_WEB_SUFFIX = frozenset({".html", ".htm", ".css", ".scss", ".js", ".mjs", ".cjs"})
_EN_EDIT_FALLBACK = re.compile(
    r"(?i)\b(add|remove|delete|change|update|edit|fix|insert|modify|create|build|write|"
    r"implement|refactor|rewrite|optimize|convert|migrate|extract|clean\s*up|dedupe)\b"
)


_URL = re.compile(r"(?i)\b(?:file|https?)://[^\s<>\"'`]+")
_ABSOLUTE_PATH = re.compile(r"(?i)(?<![\w/])(?:[a-z]:[\\/]|/)[^\s<>\"'`]+")


def without_urls(text: str) -> str:
    """A pasted address (browser error, stack trace) is not a workspace path."""
    return _URL.sub(" ", text or "")


def paths_in_message(text: str, *, workspace: Path | None = None) -> set[str]:
    if not text:
        return set()
    text = without_urls(text)
    found: set[str] = set()
    for m in _PATH_RE.finditer(text):
        raw = m.group(1).replace("\\", "/").lstrip("./")
        if ".." in raw:
            continue
        if workspace and not (workspace / raw).exists() and "/" not in raw:
            continue
        found.add(raw)
    for m in _HTML_FILE_LOOSE.finditer(text):
        raw = m.group(1).replace("\\", "/").lstrip("./")
        if ".." not in raw:
            found.add(raw)
    return found


def html_paths_in_message(text: str) -> set[str]:
    text = without_urls(text)
    out: set[str] = set()
    out |= paths_in_message(text)
    for m in _HTML_FILE_LOOSE.finditer(text):
        raw = m.group(1).replace("\\", "/").lstrip("./")
        if ".." not in raw:
            out.add(raw)
    return {p for p in out if PurePosixPath(p).suffix.lower() in (".html", ".htm")}


def has_structural_markup_cue(text: str) -> bool:
    if not text:
        return False
    return bool(_HTML_SNIPPET.search(text) or _DOM_HINT.search(text))


def has_web_path_cue(text: str, *, workspace: Path | None = None) -> bool:
    for rel in paths_in_message(text, workspace=workspace):
        if PurePosixPath(rel).suffix.lower() in _WEB_SUFFIX:
            return True
    return False


def is_pure_question(text: str) -> bool:
    t = (text or "").strip()
    if not t.endswith("?"):
        return False
    return not (paths_in_message(text) or has_structural_markup_cue(text))


def user_vision_qa_intent(
    user_text: str,
    *,
    vision_summary_in_message: bool = False,
    workspace: Path | None = None,
) -> bool:
    """Screenshot describe-only — answer from vision text, not project_tree or edits."""
    if not user_text:
        return False
    user_part = user_message_part(user_text)
    if user_visual_recreate_intent(user_part):
        return False
    if _IMAGE_QA.search(user_part):
        if user_fix_intent(user_part):
            return False
        if _I18N_FIX.search(user_part) or _EN_EDIT_FALLBACK.search(user_part) or _I18N_EDIT.search(
            user_part
        ):
            if not re.search(r"(?iu)\bdescribe\b", user_part):
                return False
        return True
    if _IMAGE_REFERENCE.search(user_part) and not (
        user_fix_intent(user_part) or _I18N_EDIT.search(user_part)
    ):
        return True
    if vision_summary_in_message or _VISION_SUMMARY_MARKER in user_text:
        if user_fix_intent(user_part):
            return False
        if _I18N_FIX.search(user_part) or _EN_EDIT_FALLBACK.search(user_part) or _I18N_EDIT.search(
            user_part
        ):
            return False
        if _I18N_READ.search(user_part) and _PROJECT_READ.search(user_part):
            return False
        if re.search(r"(?iu)\b(image|screenshot|picture)\b", user_part) and not re.search(
            r"(?iu)\b(fix|repair|broken|bug|wrong|issue)\b",
            user_part,
        ):
            return True
    return False


# Always "not now", whatever else the message says.
_HOLD_EDITS = re.compile(
    r"(?iu)\b(?:"
    r"no\s+(?:file\s+)?edits?\s+(?:yet|until|for\s+now)|"
    r"without\s+(?:edit|editing|changing|making\s+changes)\b|"
    r"wait\s+for\s+(?:my\s+)?(?:approval|go[-\s]?ahead|confirmation|ok)|"
    r"until\s+i\s+(?:approve|confirm|say\s+so)"
    r")\b"
)
# "Do not change …" as an instruction: at the start of a clause. "The colors do not change" is
# a bug report, not an instruction.
_DO_NOT_EDIT = re.compile(
    r"(?imu)(?:^|[.!?;:,\n—–-]|\b(?:but|and|please|just|also|so|you|then))[\s*•]*"
    r"(?:don['’]?t|do\s+not)\s+(?:edit|change|modify|touch)\b(?P<what>[^.!?;\n]*)"
)
_NOTHING_AT_ALL = re.compile(
    r"(?iu)^\s*(?:$|,|(?:it|them|this|yet|now|any|anything|something|the\s+code|code|(?:the\s+|my\s+)?files?|"
    r"the\s+project)\b(?!\s+else\b))"
)
_BEFORE_EDITING = re.compile(
    r"(?iu)\bbefore\s+(?:you\s+)?(?:edit|change|modify|touch|write|mak(?:e|ing)\s+(?:any\s+)?(?:changes|edits)|"
    r"editing|changing|modifying|touching|writing|any\s+(?:changes|edits?))\b"
)
_REVIEW_FIRST = re.compile(r"(?iu)\bfirst\b.{0,80}\b(?:edit|change|changes|editing)\b")
_TALK_FIRST = re.compile(
    r"(?iu)\b(?:suggest|propose|recommend|show|tell|explain|describe|list|outline|review|ask|discuss|"
    r"plan|summari[sz]e|read|check\s+with\s+me|let\s+me)\b"
)
_FIX_ORDER = re.compile(r"(?iu)\b(?:fix|repair|correct|resolve|solve)\b")

_SUGGEST_IMPROVEMENTS = re.compile(
    r"(?iu)\b(suggest|propose|recommend)\b.{0,96}\b("
    r"improvement|improvements|ideas|feedback|options|changes"
    r")\b"
)


def _holds_edits(part: str) -> bool:
    """The message asks for an answer in chat before any file changes.

    Only instructions count. Bug reports are full of the same words ("the first point …
    changes the curve", "the value does not change"), and reading one of those as a hold
    leaves the model without edit tools.
    """
    if _HOLD_EDITS.search(part):
        return True
    wants_work = bool(
        _I18N_FIX.search(part) or _EN_EDIT_FALLBACK.search(part) or _I18N_EDIT.search(part)
    )
    for m in _DO_NOT_EDIT.finditer(part):
        what = m.group("what")
        later = bool(_FIX_ORDER.search(part[m.end():]))
        if _NOTHING_AT_ALL.search(what):
            # "Do not edit yet. Repeat my steps … Then fix it." gives an order, not a stop.
            if not later:
                return True
        elif not wants_work:
            return True  # otherwise "fix X, do not touch Y" only limits the files
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", part):
        if _BEFORE_EDITING.search(sentence):
            if _TALK_FIRST.search(sentence) or not _FIX_ORDER.search(part):
                return True
        elif _REVIEW_FIRST.search(sentence) and _TALK_FIRST.search(sentence):
            return True
    return False


def user_defer_edit_intent(user_text: str) -> bool:
    """User wants review or suggestions in chat before any writes this turn."""
    if not user_text:
        return False
    part = user_message_part(user_text)
    if _holds_edits(part):
        return True
    if user_fix_intent(part):
        return False
    if _SUGGEST_IMPROVEMENTS.search(part) and not re.search(
        r"(?iu)\b(now|immediately|right\s+away|go\s+ahead\s+and)\b",
        part,
    ):
        return True
    return False


def user_read_only_intent(user_text: str, workspace: Path | None = None) -> bool:
    """Structural read/explain — works without English-only verbs."""
    if not user_text:
        return False
    part = user_message_part(user_text)
    if user_snapshot_copy_turn(part):
        return False
    if user_visual_recreate_intent(part):
        return False
    if user_defer_edit_intent(part):
        return True
    if user_fix_intent(user_text):
        return False
    if user_vision_qa_intent(user_text, workspace=workspace):
        return False
    if _I18N_EDIT.search(part) or has_structural_markup_cue(user_text):
        return False
    if is_pure_question(user_text):
        return True
    if _PROJECT_READ.search(user_text) and not _I18N_EDIT.search(user_text):
        return True
    if _I18N_READ.search(user_text) and not _I18N_EDIT.search(user_text):
        if _EDIT_AFTER_REVIEW.search(user_text) or _EN_EDIT_FALLBACK.search(user_text):
            return False
        return True
    return False


def user_has_edit_intent(user_text: str, workspace: Path | None = None) -> bool:
    if not user_text:
        return False
    user_part = user_message_part(user_text)
    if user_snapshot_copy_turn(user_part):
        return True
    if user_visual_recreate_intent(user_part):
        return True
    if user_vision_qa_intent(user_part, workspace=workspace):
        return False
    if user_read_only_intent(user_part, workspace):
        return False
    if _I18N_EDIT.search(user_part) or _EN_EDIT_FALLBACK.search(user_part):
        return True
    if has_structural_markup_cue(user_part):
        return True
    if has_web_path_cue(user_part, workspace=workspace) and not is_pure_question(user_part):
        return True
    if paths_in_message(user_part, workspace=workspace) and not is_pure_question(user_part):
        return True
    return False


def _functional_break(part: str) -> bool:
    """A reported malfunction; "do not change the footer" is an instruction, not one."""
    return bool(_FUNCTIONAL_WEB_BREAK.search(_DO_NOT_EDIT.sub(" ", part)))


def user_fix_intent(user_text: str) -> bool:
    if not user_text:
        return False
    if _I18N_FIX.search(user_text):
        return True
    if _WEB_BROKEN_CUE.search(user_text) or _functional_break(user_text):
        return True
    if re.search(
        r"(?iu)\b(?:doesn'?t|don'?t|won'?t|does\s+not|isn'?t|aren'?t)\s+\w+",
        user_text,
    ) and re.search(r"(?iu)\bwhen\b", user_text):
        return True
    if re.search(r"(?iu)\b(is\s+)?wrong\b", user_text) and re.search(
        r"(?iu)\bwhen\b", user_text
    ):
        return True
    if re.search(
        r"(?iu)\b(wrong|incorrect|broken|buggy)\b", user_text
    ) and re.search(
        r"(?iu)\b(cart|total|price|coupon|checkout|payment|tax)\b", user_text
    ):
        return True
    if re.search(
        r"(?iu)\b(?:reloads?|refresh(?:es)?)\b.*\b(?:data|lost|form|submitted)\b",
        user_text,
    ) or re.search(r"(?iu)\b(?:data|submitted)\b.*\b(?:lost|disappear)", user_text):
        return True
    if re.search(r"(?iu)\b(?:closes?\s+immediately|right\s+away)\b", user_text):
        return True
    if re.search(r"(?iu)\busers\s+say\b", user_text):
        return True
    if re.search(r"(?iu)\bshows?\s+nan\b|\bnan\b.*\b(?:total|cart|price)\b", user_text):
        return True
    if paths_in_message(user_text) and re.search(
        r"(?i)(error|exception|fail|broken|invalid|syntax|\d{3,4})",
        user_text,
    ):
        return True
    return False


def user_visual_qa_intent(user_text: str) -> bool:
    return bool(_I18N_VISUAL.search(user_text or ""))


SMOKE_FIX_PASS_PREFIX = "[mAgent smoke fix pass]"
_SMOKE_FIX_PASS_TAG = re.compile(r"(?i)\[mAgent smoke fix pass\]")
_SMOKE_FIX_CMD = re.compile(r"(?i)^/smokefix\b")


def user_smoke_fixup_turn(user_text: str) -> bool:
    """Dedicated contrast/theme pass (/smokefix or tagged user line)."""
    text = (user_text or "").strip()
    if not text:
        return False
    if _SMOKE_FIX_CMD.match(text):
        return True
    return _SMOKE_FIX_PASS_TAG.search(text) is not None


_SMOKE_QA_EXPLICIT = re.compile(
    r"(?iu)(?:/smoke(?:fix)?\b|smoke\s*test|run_web_smoke|browser\s*check|visual\s*qa)"
)
_THEME_SMOKE_CUE = re.compile(
    r"(?iu)\b("
    r"theme\s*toggle|#theme-toggle|dark\s*theme|light\s*theme|"
    r"toggle\s+contrast|contrast\s+.*\btoggle\b|toggle\b.*\bcontrast"
    r")\b"
)
_VISUAL_PROPERTY = re.compile(
    r"(?iu)\b("
    r"contrast|readability|legibility|visibility|"
    r"colors?|colours?|backgrounds?|foregrounds?|"
    r"border[- ]colors?|box-shadows?|opacity|transparen\w*|"
    r"readable|legible|"
    r"highlight|shade|tint|hue|brightness|"
    r"dark\s*mode|light\s*mode"
    r")\b"
)
_UI_CONTAINER = re.compile(
    r"(?iu)\b("
    r"sections?|cards?|panels?|widgets?|components?|blocks?|tiles?|"
    r"headers?|footers?|sidebars?|nav(?:bars?)?|menus?|modals?|dialogs?|"
    r"forms?|inputs?|fields?|buttons?|tables?|rows?|cells?|lists?|items?|"
    r"heroes?|banners?|containers?|wrappers?|regions?|areas?|columns?|"
    r"grids?|galleries?|carousels?|tabs?|accordions?|toolbars?|asides?|"
    r"pages?|screens?|views?"
    r")\b"
)
_EDIT_VERB_NEAR_VISUAL = re.compile(
    r"(?iu)\b(?:fix|improve|increase|adjust|tweak|enhance|better|update|change|make)\b"
    r"[\w\s\-'\",]{0,96}\b(?:contrast|readability|legibility|readable|legible|"
    r"colors?|colours?|backgrounds?|visible)\b"
)


def _class_targets_in_message(text: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for m in re.finditer(r"(?<![\w./\\])(\.[a-z][\w-]*)", text, re.I):
        tok = m.group(1)
        low = tok.lower()
        if low not in seen:
            seen.add(low)
            out.append(tok)
    return out


def _quoted_ui_labels(text: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for m in re.finditer(r"""["']([^"']{3,80})["']""", text):
        label = m.group(1).strip()
        if not label or label.lower() in seen:
            continue
        seen.add(label.lower())
        out.append(label)
    return out[:6]


def user_contrast_edit_task(user_text: str, workspace: Path | None = None) -> bool:
    """Surgical visual edit (colors/contrast/backgrounds) on user-named UI — not browser QA."""
    if not user_text or user_read_only_intent(user_text, workspace):
        return False
    if not user_has_edit_intent(user_text, workspace):
        return False
    if user_smoke_fixup_turn(user_text):
        return False
    part = user_message_part(user_text)
    if _SMOKE_QA_EXPLICIT.search(part):
        return False
    if _THEME_SMOKE_CUE.search(part):
        return False
    if _WEB_BROKEN_CUE.search(part) or _functional_break(part):
        return False
    if user_form_control_repair_turn(user_text, workspace):
        return False
    if _EDIT_VERB_NEAR_VISUAL.search(part):
        return True
    if not _VISUAL_PROPERTY.search(part):
        return False
    if _UI_CONTAINER.search(part):
        return True
    if _named_dom_targets(part) or _class_targets_in_message(part):
        return True
    if has_structural_markup_cue(part):
        return True
    if _quoted_ui_labels(part):
        return True
    if paths_in_message(part, workspace=workspace) and (
        _UI_CONTAINER.search(part)
        or _named_dom_targets(part)
        or _class_targets_in_message(part)
    ):
        return True
    return False


# Clearer alias for callers/docs — same behavior.
user_surgical_visual_edit_task = user_contrast_edit_task


def user_requested_smoke_contrast_audit(user_text: str, workspace: Path | None = None) -> bool:
    """WCAG contrast during built-in smoke — only when the user asked for contrast/QA, not on every smoke run."""
    from magent import config

    if config.BUILTIN_WEB_SMOKE_CONTRAST:
        return True
    if not (user_text or "").strip():
        return False
    if user_smoke_fixup_turn(user_text):
        return True
    part = user_message_part(user_text)
    if _SMOKE_QA_EXPLICIT.search(part) and re.search(
        r"(?iu)\b(contrast|wcag|readability|legibility)\b",
        part,
    ):
        return True
    if _THEME_SMOKE_CUE.search(part) and _SMOKE_QA_EXPLICIT.search(part):
        return True
    if user_contrast_edit_task(user_text, workspace):
        return True
    return False


def user_wants_smoke_driven_fixes(user_text: str) -> bool:
    """True when the user asked for browser QA — not a surgical contrast edit."""
    if not user_text:
        return False
    if user_smoke_fixup_turn(user_text):
        return True
    part = user_message_part(user_text)
    if _SMOKE_QA_EXPLICIT.search(part):
        return True
    if user_contrast_edit_task(user_text):
        return False
    if _THEME_SMOKE_CUE.search(part):
        return True
    if user_visual_qa_intent(user_text) and not user_has_edit_intent(user_text):
        return True
    if user_fix_intent(user_text) and re.search(
        r"(?iu)\b(wcag|a11y|accessib(?:ility)?)\s*(?:audit|check|test)\b", part
    ):
        return True
    return False


def user_scoped_edit_turn(user_text: str, workspace: Path | None = None) -> bool:
    """Edit turn where mid-turn smoke and smoke-gate auto-fix should stay off."""
    if not user_text or user_read_only_intent(user_text, workspace):
        return False
    if not user_has_edit_intent(user_text, workspace):
        return False
    if user_web_repair_turn(user_text, workspace):
        return False
    part = user_message_part(user_text)
    if user_smoke_fixup_turn(user_text) or _SMOKE_QA_EXPLICIT.search(part):
        return False
    if user_contrast_edit_task(user_text, workspace):
        return True
    return not user_wants_smoke_driven_fixes(user_text)


_LAYOUT_EDIT = re.compile(
    r"(?iu)\b("
    r"footer|header|navbar|nav\s*bar|alignment|align(?:ed)?|"
    r"layout|position(?:ing)?|spacing|viewport|sticky|"
    r"main\s*column|sidebar\s*layout|flex(?:box)?|one\s+row"
    r")\b"
)
_WEB_BROKEN_CUE = re.compile(
    r"(?iu)\b("
    r"broken|regression|bug(?:gy)?|crash|console\s+error|"
    r"not\s+working|doesn'?t\s+work|accordion|toggle\s+broken|"
    r"script\s+error|throws|exception"
    r")\b"
)

_FORM_CONTROL_BROKEN = re.compile(
    r"(?iu)\b("
    r"slider|sliders|opacity\s+(?:slider|control)s?|range\s+input|"
    r"doesn'?t\s+drag|won'?t\s+drag|thumb|"
    r"color\s+stop|place\s+slider|position\s+slider|"
    r"preview\s+section|gradient\s+preview|center\s+point|add\s+new\s+gradient"
    r")\b"
)
_FUNCTIONAL_WEB_BREAK = re.compile(
    r"(?iu)\b("
    r"does\s+not\s+(?:work|change|update|affect|move|play|start|open|respond|save|load)|"
    r"(?:do\s+not|don'?t)\s+(?:work|change|update|move|play|start|open|respond|save|load)|"
    r"stop(?:s|ped)?\s+working|no\s+longer\s+works?|"
    r"not\s+chang(?:e|ing)|"
    r"clicking\b.*\b(?:does\s+not|won'?t|doesn'?t)|"
    r"work\s+entirely|not\s+work\s+entirely"
    r")\b"
)


_REVERT_TURN = re.compile(
    r"(?iu)\b("
    r"revert|roll\s*back|rollback|undo\s+changes|restore|"
    r"previous\s+state|before\s+we\s+added|go\s+back|"
    r"put\s+it\s+back|way\s+it\s+was|unbroken|working\s+again"
    r")\b"
)

_EXTEND_EXISTING = re.compile(
    r"(?iu)\b("
    r"add\s+(?:a\s+)?new|new\s+feature|extend|layer|layers|"
    r"multiple\s+\w+|support\s+for\s+more|enhance|upgrade|"
    r"without\s+breaking|keep\s+existing"
    r")\b"
)


_SNAPSHOT_COPY = re.compile(
    r"(?iu)("
    r"\b(back\s*up|backup)\b.{0,100}\b(state|files?|project|code|app|page|folder|html|css|js|current)\b|"
    r"\b(back\s*up|backup)\s+(the\s+)?(current|all|everything|project|files?)\b|"
    r"\bmake\s+(a\s+)?(back\s*up|backup|snapshot)\b|"
    r"\b(create|save)\s+(a\s+)?(back\s*up|backup|snapshot)\b|"
    r"\bsnapshot\b.{0,60}\b(files?|state|project|html|css|js|current)\b|"
    r"\b(save|make)\s+(a\s+)?copy\s+of\b.{0,60}\b(files?|project|state|html|css|js|folder)\b|"
    r"\bcopy\s+(all\s+)?(the\s+)?(current\s+)?(files?|html|css|js)\b.{0,80}\b(backup|folder|director)"
    r")"
)


def user_snapshot_copy_turn(user_text: str, workspace: Path | None = None) -> bool:
    """User wants a disk snapshot of files — copy bytes, do not read then rewrite."""
    if not user_text:
        return False
    part = user_message_part(user_text)
    if not part:
        return False
    if user_visual_recreate_intent(part) or _IMAGE_REFERENCE.search(part):
        return False
    if user_revert_turn(part) and not re.search(
        r"(?iu)\b(make|create|save)\s+(a\s+)?(back\s*up|backup|snapshot)\b",
        part,
    ):
        return False
    return bool(_SNAPSHOT_COPY.search(part))


def user_pure_snapshot_copy_turn(user_text: str, workspace: Path | None = None) -> bool:
    """Backup/copy-only — not mixed with a fix/edit or inspect request."""
    if not user_snapshot_copy_turn(user_text, workspace):
        return False
    if user_fix_intent(user_text):
        return False
    part = user_message_part(user_text)
    if _I18N_READ.search(part):
        return False
    return True


def user_revert_turn(user_text: str, workspace: Path | None = None) -> bool:
    """Explicit rollback/revert only — not generic 'broken' fix requests."""
    if not user_text:
        return False
    part = user_message_part(user_text)
    return bool(_REVERT_TURN.search(part))


_GIT_REMOTE_TURN = re.compile(
    r"(?iu)\bgit\s+(push|pull|fetch|clone)\b|\b(push|pull|fetch)\b[^.\n]{0,40}\b(origin|remote|upstream|github|gitlab|"
    r"bitbucket|branch|commits?|changes)\b|\bclone\b[^.\n]{0,60}(\brepo(sitory)?\b|https?://|git@)|"
    r"\b(commit\s+and\s+push|push\s+(it|them|this|that|my|the|to))\b"
)


def user_git_remote_turn(user_text: str) -> bool:
    """The request is about pushing, pulling, fetching or cloning git: offer the git network tools."""
    if not user_text:
        return False
    return bool(_GIT_REMOTE_TURN.search(user_message_part(user_text)))


_MCP_SETUP_TURN = re.compile(r"(?iu)\bmcp\b|\bmodel\s+context\s+protocol\b")
_MCP_SERVER_ACTION = re.compile(
    r"(?iu)\b(connect(ion|ed|ing)?|set\s*up|setup|configur\w*|install\w*|test\w*|check\w*|sign\s*in|log\s*in|"
    r"login|auth\w*|reconnect\w*|work(s|ing)?)\b"
)


def user_mcp_setup_turn(user_text: str, server_names: Collection[str] = ()) -> bool:
    """The request is about adding, fixing or testing an MCP connection: offer the MCP setup tools.

    ``server_names``: configured servers — "is the linear connection working?" names one without saying MCP.
    """
    if not user_text:
        return False
    part = user_message_part(user_text)
    if _MCP_SETUP_TURN.search(part):
        return True
    if not server_names or not _MCP_SERVER_ACTION.search(part):
        return False
    low = part.lower()
    return any(
        re.search(rf"(?<![\w-]){re.escape(n.lower())}(?![\w-])", low) for n in server_names if len(n) >= 3
    )


_FIGMA_WORD = re.compile(r"(?iu)(?<![\w-])figma(?![\w-])")
# "create a simple CLI bridge to Figma", "write a Figma plugin that …" — not "create a poster in Figma
# using the plugin": a word like "in", "with" or "using" before the noun means the tool is only used.
_BUILD_CODE_FOR_APP = re.compile(
    r"(?iu)\b(create|build|write|make|implement|develop|code|scaffold|generate|set\s*up)\b"
    r"(?:\s+(?!(?:using|with|via|through|in|on|inside|into|from|by)\b)[\w.+#/'-]+){0,6}?\s+"
    r"(cli|command[- ]line(?:\s+tool)?|bridge|script|plugin|server|integration|connector|daemon|sdk|"
    r"library|wrapper|api\s+client|websocket)s?\b"
)
_OWN_BRIDGE = re.compile(r"(?iu)\b(my|our|the|this|own|that)\s+(?:[\w-]+\s+){0,2}(bridge|cli)\b")


def user_figma_turn(user_text: str) -> bool:
    """The request names Figma."""
    return bool(user_text) and bool(_FIGMA_WORD.search(user_message_part(user_text)))


def user_figma_bridge_build_turn(user_text: str) -> bool:
    """The user wants their own Figma integration built as code (a CLI, bridge, plugin …).

    That is a coding task in the workspace: the Figma tools mAgent already has are not the answer.
    """
    if not user_figma_turn(user_text):
        return False
    return bool(_BUILD_CODE_FOR_APP.search(user_message_part(user_text)))


def user_own_figma_bridge_turn(user_text: str) -> bool:
    """Figma work through a bridge the user built ("use my bridge to add a page") — not opencode-figma."""
    part = user_message_part(user_text)
    if not user_figma_turn(part) or re.search(r"(?iu)opencode", part):
        return False
    return bool(_OWN_BRIDGE.search(part)) and not user_figma_bridge_build_turn(part)


def user_extend_existing_turn(user_text: str, workspace: Path | None = None) -> bool:
    if not user_text or user_read_only_intent(user_text, workspace):
        return False
    if not user_has_edit_intent(user_text, workspace):
        return False
    part = user_message_part(user_text)
    if not _EXTEND_EXISTING.search(part):
        return False
    if workspace is not None and (workspace.resolve() / "index.html").is_file():
        return True
    return has_web_path_cue(part, workspace=workspace)


def user_form_control_repair_turn(user_text: str, workspace: Path | None = None) -> bool:
    """Fix broken range/slider/opacity controls — inject CSS+JS scope guidance."""
    if not user_text:
        return False
    if user_read_only_intent(user_text, workspace):
        return False
    part = user_message_part(user_text)
    if not _FORM_CONTROL_BROKEN.search(part):
        return False
    return user_fix_intent(part) or _WEB_BROKEN_CUE.search(part) or _I18N_FIX.search(part)


_UI_FEATURE = re.compile(
    r"(?iu)\b("
    r"expand|collapse|collaps(?:e|ible|ing)|accordion|drawer|"
    r"hamburger|show\s*/\s*hide|toggle\s+(?:the\s+)?(?:sidebar|nav|menu)|"
    r"sidebar\s+(?:expand|collapse|toggle|open|close)|"
    r"(?:expand|collapse)\s*/\s*(?:expand|collapse)"
    r")\b"
)


def user_ui_feature_turn(user_text: str, workspace: Path | None = None) -> bool:
    """Add interactive UI behavior (sidebar collapse, accordion, toggles) — HTML+CSS+JS."""
    if not user_text or user_read_only_intent(user_text, workspace):
        return False
    if not user_has_edit_intent(user_text, workspace):
        return False
    if user_wants_smoke_driven_fixes(user_text):
        return False
    part = user_message_part(user_text)
    if not _UI_FEATURE.search(part):
        return False
    if user_web_repair_turn(user_text, workspace) and _WEB_BROKEN_CUE.search(part):
        return False
    return True


def user_layout_edit_turn(user_text: str, workspace: Path | None = None) -> bool:
    """Header/footer/alignment/layout tasks — scoped CSS/HTML, not full web-repair loops."""
    if not user_text or user_read_only_intent(user_text, workspace):
        return False
    if not user_has_edit_intent(user_text, workspace):
        return False
    if user_wants_smoke_driven_fixes(user_text):
        return False
    part = user_message_part(user_text)
    if _WEB_BROKEN_CUE.search(part) or _functional_break(part):
        return False  # "the position animation stops working" is a bug, not a layout wish
    if user_form_control_repair_turn(user_text, workspace):
        return False
    return bool(_LAYOUT_EDIT.search(part))


def user_web_repair_turn(user_text: str, workspace: Path | None = None) -> bool:
    """Fix/repair on an existing HTML/CSS/JS pipeline — tight edit discipline, defer smoke."""
    if not user_text or user_read_only_intent(user_text, workspace):
        return False
    if not user_has_edit_intent(user_text, workspace):
        return False
    if user_smoke_fixup_turn(user_text):
        return False
    part = user_message_part(user_text)
    if user_form_control_repair_turn(user_text, workspace):
        return True
    if (
        workspace is not None
        and (workspace.resolve() / "index.html").is_file()
        and user_fix_intent(part)
        and (_WEB_BROKEN_CUE.search(part) or _functional_break(part))
    ):
        return True
    if user_layout_edit_turn(user_text, workspace) and not _WEB_BROKEN_CUE.search(part):
        return False
    if _SMOKE_QA_EXPLICIT.search(part) or re.search(
        r"(?iu)\b(wcag|a11y)\s*(?:audit|check|test)\b", part
    ):
        return False
    if user_contrast_edit_task(user_text, workspace):
        return False
    if user_minimal_edit_scope(user_text, workspace):
        return False
    if not (user_fix_intent(part) or _I18N_FIX.search(part)):
        return False
    _WEB_FILE_TOKEN = re.compile(r"(?i)\b[\w./\\-]+\.(?:css|scss|js|mjs|cjs|html?)\b")
    named_web = has_web_path_cue(part, workspace=workspace) or bool(_WEB_FILE_TOKEN.search(part))
    if workspace is not None and (workspace.resolve() / "index.html").is_file():
        return named_web or has_structural_markup_cue(part)
    return named_web


_MINIMAL_EDIT = re.compile(
    r"(?iu)\b("
    r"only\s+remove|just\s+remove|only\s+delete|just\s+delete|"
    r"only\s+drop|just\s+drop|"
    r"nothing\s+else|do\s+not\s+change\s+anything\s+else|don't\s+change\s+anything\s+else|"
    r"single\s+property|one\s+property|one\s+rule|one\s+line|"
    r"minimal\s+change|surgical\s+change|small\s+change\s+only"
    r")\b"
)


def user_minimal_edit_scope(user_text: str, workspace: Path | None = None) -> bool:
    """One surgical file tweak — finish after success, no collateral fixes."""
    if not user_text or user_read_only_intent(user_text, workspace):
        return False
    if not user_has_edit_intent(user_text, workspace):
        return False
    if user_wants_smoke_driven_fixes(user_text):
        return False
    if _MINIMAL_EDIT.search(user_text):
        return True
    if re.search(
        r"(?iu)\b(remove|delete|drop)\b[\w\s\-:]{0,48}\b(property|declaration|rule|line)\b",
        user_text,
    ):
        return True
    return False


def turn_contrast_edit_suffix(user_text: str, workspace: Path | None = None) -> str:
    """Scoped instructions for any surgical visual edit (not site-specific)."""
    if not user_contrast_edit_task(user_text, workspace):
        return ""
    part = user_message_part(user_text)
    hints: list[str] = []
    ids = _named_dom_targets(part)
    classes = _class_targets_in_message(part)
    if ids or classes:
        hints.append(
            "Named selectors this turn: " + ", ".join(ids + classes) + "."
        )
    labels = _quoted_ui_labels(part)
    if labels:
        hints.append(
            "User-named labels: "
            + ", ".join(repr(x) for x in labels)
            + " — search_in_files or read HTML to find matching markup/classes."
        )
    paths = sorted(paths_in_message(part, workspace=workspace))
    file_line = ""
    style_paths = [p for p in paths if PurePosixPath(p).suffix.lower() in (".css", ".scss")]
    if style_paths:
        file_line = "Edit files: " + ", ".join(style_paths) + "."
    elif paths:
        file_line = "User paths: " + ", ".join(paths[:8]) + "."
    elif workspace is not None and (workspace.resolve() / "index.html").is_file():
        file_line = (
            "Static web project — read the stylesheet(s) linked from index.html "
            "unless the user named a path."
        )
    focus = " ".join(h for h in [file_line, *hints] if h)
    return (
        "\n\n---\n"
        "[mAgent surgical visual edit] Change only the colors/contrast/backgrounds the user "
        "named — this is not a browser QA pass.\n"
        f"{focus}\n"
        "Workflow: read_file (line_numbers) → edit_file (4–12 lines) → "
        "validate_syntax on touched file(s) once → reply done with no more tools.\n"
        "• Prefer existing CSS variables/tokens; do not restyle the whole site.\n"
        "• Do NOT call run_web_smoke mid-turn unless they asked for /smoke or a smoke test.\n"
        "• Do not expand to global theme, unrelated sections, or components they did not name."
    )


def turn_minimal_edit_suffix(user_text: str, workspace: Path | None = None) -> str:
    if not user_minimal_edit_scope(user_text, workspace):
        return ""
    return (
        "\n\n---\n"
        "[mAgent minimal change] One surgical edit only. After it succeeds on disk, "
        "reply done with a one-line summary and do not call any more tools. "
        "Do not fix contrast, theme, validation warnings, or other properties."
    )


_CHART_WIDGET_CUE = re.compile(
    r"(?iu)\b("
    r"chart|canvas|graph|plot|losschart|barchart|linechart|"
    r"empty\s+(chart|canvas|graph|div)|#[\w-]*chart[\w-]*"
    r")\b"
)


def _named_dom_targets(user_text: str) -> list[str]:
    """Hash-ids and obvious element names the user named this turn."""
    if not user_text:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for m in re.finditer(r"#[\w-]{2,}", user_text):
        tok = m.group(0)
        if tok.lower() not in seen:
            seen.add(tok.lower())
            out.append(tok)
    return out


def turn_ui_feature_suffix(user_text: str, workspace: Path | None = None) -> str:
    if not user_ui_feature_turn(user_text, workspace):
        return ""
    return (
        "\n\n---\n"
        "[mAgent UI feature] Wire interactive behavior in markup + CSS + JS.\n"
        "Workflow: read_file the entry page around the target (line_numbers) → "
        "edit_file → read_file the stylesheet rule for that selector "
        "(not only :root) → read_file the script that attaches listeners → "
        "validate_syntax on touched files → run_tests/run_check if available.\n"
        "• Re-use existing CSS variables and toggle classes on containers the markup already uses.\n"
        "• Do not change theme-toggle logic, contrast, or run_web_smoke unless asked."
    )


def turn_layout_edit_suffix(user_text: str, workspace: Path | None = None) -> str:
    if not user_layout_edit_turn(user_text, workspace):
        return ""
    return (
        "\n\n---\n"
        "[mAgent layout edit] Header/footer/alignment only — finish in a few tool steps.\n"
        "Workflow: read_file entry HTML + linked CSS (line_numbers) → edit_file "
        "(small hunks) → validate_syntax on touched paths once → reply done.\n"
        "• Prefer flexbox for column layout; keep footers in the main content column unless "
        "the page already uses a fixed nav pattern.\n"
        "• Do not change theme-toggle JS, run_web_smoke, contrast, or unrelated components."
    )


def turn_scope_user_suffix(user_text: str, workspace: Path | None = None) -> str:
    if user_minimal_edit_scope(user_text, workspace):
        return turn_minimal_edit_suffix(user_text, workspace)
    if user_contrast_edit_task(user_text, workspace):
        return turn_contrast_edit_suffix(user_text, workspace)
    ui = turn_ui_feature_suffix(user_text, workspace)
    layout = turn_layout_edit_suffix(user_text, workspace)
    prefix = ui + layout
    if not user_scoped_edit_turn(user_text, workspace):
        return prefix
    part = user_message_part(user_text)
    dom_bits: list[str] = []
    ids = _named_dom_targets(part)
    if ids:
        dom_bits.append(
            "Named DOM targets this turn: "
            + ", ".join(ids)
            + ". Only change JS/CSS/HTML that wires those targets."
        )
    if _CHART_WIDGET_CUE.search(part):
        dom_bits.append(
            "Chart/canvas task: fix init, data binding, and container markup for the "
            "named chart(s) — not page-wide h1/body/contrast polish."
        )
    focus = " ".join(dom_bits)
    if focus:
        focus = focus + " "
    scope = (
        "\n\n---\n"
        "[mAgent task scope] Do only what the user's current message asks — not older "
        "sessions or project memory. "
        f"{focus}"
        "Ignore web smoke, contrast ratios, h1 heading color, theme, and similar QA "
        "from earlier chat turns or old tool output unless the user asked for browser QA "
        "or contrast in this message. "
        "Do not expand into unrelated areas (global theme, dark mode, other components). "
        "Do not call run_web_smoke mid-turn unless they asked for browser/QA/smoke."
    )
    if prefix and prefix.strip() not in scope:
        return prefix + scope
    return scope


def _scrub_path_tokens(text: str) -> str:
    scrub = text
    for rel in html_paths_in_message(text):
        scrub = re.sub(re.escape(rel), " ", scrub, flags=re.I)
    for m in _HTML_FILE_LOOSE.finditer(text):
        scrub = scrub.replace(m.group(1), " ")
    return scrub


def user_expects_entry_page_delivery(user_text: str) -> bool:
    """Likely needs index.html (or default page) — structural + i18n, not English-only."""
    if not user_text:
        return False
    named = html_paths_in_message(user_text)
    if named and not any(Path(p).name.lower() == "index.html" for p in named):
        return False
    if any(Path(p).name.lower() == "index.html" for p in named):
        return user_has_edit_intent(user_text)
    if _I18N_PAGE.search(user_text):
        return True
    if has_structural_markup_cue(user_text) and user_has_edit_intent(user_text):
        return True
    scrub = _scrub_path_tokens(user_text)
    if user_has_edit_intent(user_text) and (
        _I18N_MARKUP.search(scrub) or has_web_path_cue(user_text)
    ):
        return True
    return bool(
        user_has_edit_intent(user_text)
        and any(Path(p).name.lower() == "index.html" for p in named)
    )


def user_expects_html_delivery(user_text: str, workspace: Path | None = None) -> bool:
    if not user_text:
        return False
    scrub = _scrub_path_tokens(user_text)
    if user_read_only_intent(user_text, workspace):
        if not _I18N_MARKUP.search(scrub) and not user_expects_entry_page_delivery(
            user_text
        ):
            return False
    if user_has_edit_intent(user_text, workspace) and html_paths_in_message(user_text):
        return True
    if user_expects_entry_page_delivery(user_text):
        return True
    return bool(user_has_edit_intent(user_text, workspace) and _I18N_MARKUP.search(scrub))


def user_requests_missing_html_path(
    user_text: str, workspace: Path, norm_touched: set[str]
) -> list[str]:
    """HTML paths named in text that are still missing on disk after edits."""
    if not user_has_edit_intent(user_text, workspace):
        return []
    missing: list[str] = []
    for rel in sorted(html_paths_in_message(_ABSOLUTE_PATH.sub(" ", without_urls(user_text)))):
        norm = rel.replace("\\", "/")
        if norm.lower() == "index.html":
            continue
        if (workspace / norm).is_file():
            continue
        if norm in norm_touched or norm.lower() in {p.lower() for p in norm_touched}:
            continue
        missing.append(norm)
    return missing