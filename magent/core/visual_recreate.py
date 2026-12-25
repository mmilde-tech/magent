# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Reproduce a reference screenshot: design spec, region crops, visual compare."""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from magent import config

DESIGN_SPEC_INSTRUCTION = """You write a build spec for a coding model that cannot see the image.
The coder must rebuild this screen. Do not write a short caption.

Use these sections:

## Canvas
Page background, width, and type mood.

## Tokens
surface, text, muted, accent, radius, shadow. Give a hex color when you can see one; otherwise a plain color name.

## Regions
One block per visible region, top to bottom and left to right. For each region:
- primitive: nav, stat-row, tabs, table, card-list, form, aside, hero, footer, or other
- placement: header, main, right rail, footer, or where it sits
- copy: every visible string, in order
- treatment: fills, borders, pills, icons, alignment
- keep: the primitive the coder must not replace

## Do not simplify
Name substitutions that would make the screen wrong (for example: a table must stay a table, metric cards must stay a row of cards).
"""

CROP_INSTRUCTION = """This crop is one part of a UI screenshot. Describe only what is inside this crop.
State the primitive (nav, stat-row, tabs, table, card-list, form, aside, hero, footer, or other),
every visible string in order, colors, and alignment.
Do not invent regions outside the crop.
"""

COMPARE_INSTRUCTION = """The first image is the reference design. The second image is the page that was built.

List structural gaps only. Ignore one or two pixel differences and minor font weight.

A table shown as stacked cards is a gap. Missing chrome, a missing region, the wrong column structure,
and a missing component are gaps. Do not demand pixel-perfect gradients.

Reply with ONLY one JSON object, no markdown:
{"close_enough": false, "region": "one region to fix next", "deltas": ["short gap", "short gap"]}

Set close_enough to true only when the same regions, primitives, and visible copy are present.
At most 6 deltas. region names the single area to patch next.
"""


@dataclass
class CompareResult:
    close_enough: bool = False
    region: str = ""
    deltas: list[str] = field(default_factory=list)
    skipped: bool = False
    reason: str = ""


@dataclass
class RecreateStep:
    """What the harness should do after the coder stops."""

    status: str  # finish | continue
    guidance: str = ""
    activity: str = ""
    footnote: str = ""


def merge_design_spec(overview: str, crops: list[tuple[str, str]]) -> str:
    text = (overview or "").strip()
    useful = [(label, body.strip()) for label, body in crops if body and body.strip()]
    if not useful:
        return text
    parts = [
        text,
        "",
        "## Region crops",
        "These crops are the exact text and alignment. When a crop disagrees with the overview, follow the crop.",
    ]
    for label, body in useful:
        parts.append(f"### {label}\n{body}")
    return "\n".join(parts).strip()


def slice_recreate_crops(src: Path, dest_dir: Path) -> list[tuple[str, Path]]:
    """Write overlapping crops so small type stays readable. Empty when Pillow cannot open the file."""
    try:
        from PIL import Image  # type: ignore[import-untyped]
    except ImportError:
        return []
    try:
        with Image.open(src) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            if w < 64 or h < 64:
                return []
            boxes: list[tuple[str, tuple[int, int, int, int]]] = [
                ("top", (0, 0, w, max(48, int(h * 0.42)))),
                ("middle", (0, int(h * 0.28), w, max(int(h * 0.28) + 48, int(h * 0.72)))),
                ("bottom", (0, min(int(h * 0.62), h - 48), w, h)),
            ]
            if w / float(h) > 1.15:
                boxes.append(("right", (min(int(w * 0.62), w - 48), 0, w, h)))
            dest_dir.mkdir(parents=True, exist_ok=True)
            out: list[tuple[str, Path]] = []
            for label, box in boxes:
                left, upper, right, lower = box
                left = max(0, min(left, w - 1))
                upper = max(0, min(upper, h - 1))
                right = max(left + 1, min(right, w))
                lower = max(upper + 1, min(lower, h))
                if right - left < 48 or lower - upper < 48:
                    continue
                path = dest_dir / f"crop-{label}.png"
                rgb.crop((left, upper, right, lower)).save(path, format="PNG")
                out.append((label, path))
            return out
    except OSError:
        return []


def parse_compare_reply(text: str) -> CompareResult:
    raw = (text or "").strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s*```$", "", raw)
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        return CompareResult(skipped=True, reason="compare reply was not JSON")
    try:
        data: Any = json.loads(raw[start : end + 1])
    except json.JSONDecodeError:
        return CompareResult(skipped=True, reason="compare reply was not JSON")
    if not isinstance(data, dict):
        return CompareResult(skipped=True, reason="compare reply was not JSON")
    deltas_raw = data.get("deltas") or data.get("issues") or []
    deltas: list[str] = []
    if isinstance(deltas_raw, str) and deltas_raw.strip():
        deltas = [deltas_raw.strip()]
    elif isinstance(deltas_raw, list):
        for item in deltas_raw:
            line = str(item).strip()
            if line:
                deltas.append(line)
    deltas = deltas[:6]
    region = str(data.get("region") or "").strip() or "the largest structural gap"
    close = data.get("close_enough")
    if close is True or not deltas:
        return CompareResult(close_enough=True, region=region, deltas=[])
    if close is False:
        return CompareResult(close_enough=False, region=region, deltas=deltas)
    return CompareResult(skipped=True, reason="compare reply had no close_enough flag")


def guidance_for_deltas(region: str, deltas: list[str]) -> str:
    lines = [
        "Visual compare: the built page still does not match the reference.",
        f"Patch only this region now: {region}.",
        "Leave every other region as it is.",
        "Gaps:",
    ]
    for item in deltas[:6]:
        lines.append(f"- {item}")
    lines.append(
        "Edit the HTML/CSS for that region. Keep its primitive from the build spec. "
        "Do not replace it with a simpler widget."
    )
    return "\n".join(lines)


def _web_touched(paths: set[str] | list[str]) -> bool:
    suffixes = {".html", ".htm", ".css", ".scss", ".js", ".mjs"}
    for raw in paths:
        if Path(str(raw).replace("\\", "/")).suffix.lower() in suffixes:
            return True
    return False


def compare_built_page(
    workspace: Path,
    reference_images: list[Path],
    touched_paths: set[str] | list[str],
    *,
    pass_index: int,
) -> CompareResult:
    """Screenshot the built page and ask the vision model how it differs from the reference."""
    from magent.core.llm_chat import complete_chat
    from magent.core.text_sanitize import strip_think_blocks
    from magent.core.vision import build_user_content, downscale_images_for_vision
    from magent.core.vision_bridge import create_vision_client, vision_bridge_configured
    from magent.tools.builtin_web_smoke import capture_static_page_screenshot, resolve_primary_smoke_page

    refs = [p for p in reference_images if p.is_file()]
    if not refs:
        return CompareResult(skipped=True, reason="reference image is missing")
    page_rel = resolve_primary_smoke_page(workspace, list(touched_paths))
    if not page_rel:
        return CompareResult(skipped=True, reason="no HTML page to screenshot")
    if not vision_bridge_configured():
        return CompareResult(skipped=True, reason="vision model is not configured")
    model_id = config.VISION_MODEL_ID.strip()
    if not model_id:
        return CompareResult(skipped=True, reason="vision model is not configured")

    dest_dir = workspace.resolve() / ".local-agent" / "recreate-captures"
    dest = dest_dir / f"pass-{max(1, pass_index)}.png"
    shot_err = capture_static_page_screenshot(workspace, page_rel, dest)
    if shot_err:
        return CompareResult(skipped=True, reason=shot_err)
    paths = downscale_images_for_vision(
        [refs[0], dest],
        max_edge=config.VISION_DESCRIBE_MAX_EDGE,
    )
    content = build_user_content(COMPARE_INSTRUCTION, paths)
    from magent.core.llama_server import vision_server

    with vision_server() as start_err:
        if start_err:
            return CompareResult(skipped=True, reason=start_err[:200])
        message, err, _progress = complete_chat(
            create_vision_client(),
            model=model_id,
            messages=[{"role": "user", "content": content}],
            tools=None,
            stream=False,
        )
    if err or message is None:
        return CompareResult(skipped=True, reason=(err or "vision compare failed")[:200])
    body = strip_think_blocks(message.content or "")
    return parse_compare_reply(body)


def next_recreate_step(
    *,
    enabled: bool,
    passes_done: int,
    workspace: Path,
    reference_images: list[Path],
    touched_paths: set[str] | list[str],
    successful_edits: int,
    on_activity: Callable[[str], None] | None = None,
) -> RecreateStep:
    """After the coder stops, either finish or send one region back for another patch."""
    if not enabled or successful_edits <= 0 or not reference_images:
        return RecreateStep(status="finish")
    max_passes = max(0, config.VISUAL_RECREATE_COMPARE_PASSES)
    if passes_done >= max_passes:
        return RecreateStep(
            status="finish",
            activity="Visual compare: patch pass limit reached.",
        )
    if not _web_touched(touched_paths):
        return RecreateStep(status="finish")
    if on_activity is not None:
        on_activity("Comparing the built page to the reference screenshot…")
    try:
        result = compare_built_page(
            workspace,
            reference_images,
            touched_paths,
            pass_index=passes_done + 1,
        )
    except Exception as exc:
        return RecreateStep(
            status="finish",
            activity=f"Visual compare skipped: {exc}"[:220],
        )
    if result.skipped:
        return RecreateStep(
            status="finish",
            activity=f"Visual compare skipped: {result.reason}"[:220],
        )
    if result.close_enough:
        return RecreateStep(
            status="finish",
            activity="Visual compare: the page matches the reference structure.",
        )
    return RecreateStep(
        status="continue",
        guidance=guidance_for_deltas(result.region, result.deltas),
        activity=(
            f"Visual compare: patch {result.region} "
            f"(pass {passes_done + 1} of {max_passes})."
        ),
    )


def describe_region_crops(
    src: Path,
    *,
    describe_crop: Callable[[str, Path], tuple[str, str | None]],
) -> list[tuple[str, str]]:
    """Run describe_crop(label, path) for each slice. A failed crop is omitted."""
    if not config.VISUAL_RECREATE_REGION_CROPS:
        return []
    notes: list[tuple[str, str]] = []
    with tempfile.TemporaryDirectory(prefix="magent-crops-") as tmp:
        crops = slice_recreate_crops(src, Path(tmp))
        for label, path in crops:
            try:
                body, err = describe_crop(label, path)
            except Exception:
                continue
            if err or not (body or "").strip():
                continue
            cap = 1600
            text = body.strip()
            if len(text) > cap:
                text = text[: cap - 20] + "\n…[crop trimmed]"
            notes.append((label, text))
    return notes
