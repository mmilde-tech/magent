# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import base64
import mimetypes
import subprocess
import uuid
from pathlib import Path
from typing import Any

from magent.platform import is_macos, is_windows
from magent.platform.process import no_window_kwargs

MAX_IMAGE_BYTES = 4 * 1024 * 1024
_ALLOWED_SUFFIX = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}

# Clipboard bitmap read needs STA on Windows (default PowerShell is MTA → GetImage() = null).
_CLIPBOARD_PS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
if (-not [System.Windows.Forms.Clipboard]::ContainsImage()) { exit 2 }
$img = [System.Windows.Forms.Clipboard]::GetImage()
if ($null -eq $img) { exit 3 }
$img.Save('DESTPATH', [System.Drawing.Imaging.ImageFormat]::Png)
exit 0
"""

# Bitmap via DataObject (some Snipping Tool / app copies use this, not ContainsImage()).
_CLIPBOARD_PS_DATAOBJECT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$obj = [System.Windows.Forms.Clipboard]::GetDataObject()
if ($null -eq $obj) { exit 2 }
$bmp = $null
if ($obj.GetDataPresent([System.Windows.Forms.DataFormats]::Bitmap)) {
    $bmp = $obj.GetData([System.Windows.Forms.DataFormats]::Bitmap)
} elseif ($obj.GetDataPresent('PNG')) {
    $ms = $obj.GetData('PNG')
    if ($ms -is [byte[]]) {
        [System.IO.File]::WriteAllBytes('DESTPATH', $ms)
        exit 0
    }
}
if ($null -eq $bmp) { exit 2 }
$bmp.Save('DESTPATH', [System.Drawing.Imaging.ImageFormat]::Png)
exit 0
"""

# Win11 / Snipping Tool sometimes exposes image only via WPF clipboard.
_CLIPBOARD_PS_WPF = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationCore
if (-not [Windows.Clipboard]::ContainsImage()) { exit 2 }
$src = [Windows.Clipboard]::GetImage()
$enc = New-Object System.Windows.Media.Imaging.PngBitmapEncoder
$enc.Frames.Add([System.Windows.Media.Imaging.BitmapFrame]::Create($src))
$stream = New-Object System.IO.MemoryStream
$enc.Save($stream)
[System.IO.File]::WriteAllBytes('DESTPATH', $stream.ToArray())
exit 0
"""


_QWEN_VL_ID_MARKERS = (
    "qwen2-vl",
    "qwen2.5-vl",
    "qwen3-vl",
    "qwen-vl",
    "-vl",
    "vl-",
)


def _qwen_chat_text_only(model_id_low: str) -> bool:
    """Non-VL Qwen ids (e.g. qwen3.5-9b) must not run image QA — LM Studio may still tag them multimodal."""
    if "qwen" not in model_id_low:
        return False
    return not any(m in model_id_low for m in _QWEN_VL_ID_MARKERS)


def model_supports_vision(model_id: str, *, kind: str | None = None, capabilities: list[str] | None = None) -> bool:
    low = model_id.lower()
    if _qwen_chat_text_only(low):
        return False
    if kind and kind.lower() in ("vlm", "vision", "multimodal"):
        return True
    if capabilities and any("vision" in c.lower() or "image" in c.lower() for c in capabilities):
        return True
    return any(
        tag in low
        for tag in (
            "gemma",
            "llava",
            "vision",
            "vl-",
            "qwen2-vl",
            "qwen2.5-vl",
            "qwen3-vl",
            "qwen-vl",
            "claude-",  # every current Claude model reads images (also anthropic.claude-* on Bedrock)
        )
    )


def downscale_images_for_vision(paths: list[Path], *, max_edge: int = 960) -> list[Path]:
    """Return paths safe to send to a VLM; downscale large smoke PNGs when Pillow is available."""
    if max_edge <= 0:
        return paths
    try:
        from PIL import Image  # type: ignore[import-untyped]
    except ImportError:
        return paths
    out: list[Path] = []
    for src in paths:
        try:
            with Image.open(src) as im:
                w, h = im.size
                if max(w, h) <= max_edge:
                    out.append(src)
                    continue
                scale = max_edge / float(max(w, h))
                nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
                resized = im.convert("RGB").resize((nw, nh), Image.Resampling.LANCZOS)
                tmp = src.parent / f".vision-{src.stem}-{max_edge}{src.suffix}"
                resized.save(tmp, format=src.suffix.lstrip(". ").upper() or "PNG", optimize=True)
                out.append(tmp)
        except OSError:
            out.append(src)
    return out


def attachments_dir(workspace: Path) -> Path:
    d = workspace.expanduser().resolve() / ".local-agent" / "attachments"
    d.mkdir(parents=True, exist_ok=True)
    return d


def import_image_file(workspace: Path, source: Path) -> tuple[Path | None, str | None]:
    """Copy an image into the workspace attachments folder. Returns (path, error)."""
    src = source.expanduser().resolve()
    if not src.is_file():
        return None, f"Not a file: {source}"
    if src.suffix.lower() not in _ALLOWED_SUFFIX:
        return None, f"Unsupported image type (use: {', '.join(sorted(_ALLOWED_SUFFIX))})"
    size = src.stat().st_size
    if size > MAX_IMAGE_BYTES:
        return None, f"Image too large ({size} bytes; max {MAX_IMAGE_BYTES})."
    dest_name = f"{uuid.uuid4().hex[:10]}{src.suffix.lower()}"
    dest = attachments_dir(workspace) / dest_name
    dest.write_bytes(src.read_bytes())
    return dest, None


def _run_ps_clipboard(script: str, dest: Path) -> tuple[bool, str | None]:
    path_literal = str(dest).replace("'", "''")
    cmd = script.replace("DESTPATH", path_literal)
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-NonInteractive", "-Command", cmd],
            capture_output=True,
            text=True,
            timeout=30,
            **no_window_kwargs(),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    if proc.returncode == 2:
        return False, "no_image"
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip() or f"exit {proc.returncode}"
        return False, err
    if not dest.is_file() or dest.stat().st_size == 0:
        return False, "save_failed"
    return True, None


def _clipboard_via_pillow(dest: Path) -> tuple[bool, str | None]:
    try:
        from PIL import ImageGrab  # type: ignore[import-untyped]
    except ImportError:
        return False, "no_pillow"
    try:
        img = ImageGrab.grabclipboard()
        if img is None:
            return False, "no_image"
        img.save(dest, format="PNG")
        return True, None
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)


def _clipboard_via_desktop_tools(dest: Path) -> tuple[bool, str | None]:
    """Linux without Pillow clipboard support: wl-paste / xclip."""
    from magent.platform.desktop import clipboard_image_to_file

    got = clipboard_image_to_file(dest.parent)
    if got is None:
        return False, "no_image"
    got.replace(dest)
    return True, None


def _no_image_hint() -> str:
    if is_windows():
        return (
            "Clipboard has no image. Use Win+Shift+S, click Copy/✓, then try /attach or Ctrl+Shift+V "
            "(text from Ctrl+C is not an image)."
        )
    if is_macos():
        return (
            "Clipboard has no image. Press Cmd+Ctrl+Shift+4 to copy a screenshot region, then try /attach "
            "or Ctrl+Shift+V."
        )
    return (
        "Clipboard has no image. Copy a screenshot to the clipboard (needs wl-paste or xclip installed), "
        "then try /attach or Ctrl+Shift+V."
    )


def save_clipboard_image(workspace: Path) -> tuple[Path | None, str | None]:
    """Save the clipboard image to workspace attachments (Windows, macOS, Linux)."""
    dest = attachments_dir(workspace) / f"clipboard_{uuid.uuid4().hex[:10]}.png"

    if is_windows():
        ok, err = _run_ps_clipboard(_CLIPBOARD_PS, dest)
        if not ok and err == "no_image":
            ok, err = _run_ps_clipboard(_CLIPBOARD_PS_DATAOBJECT, dest)
        if not ok and err == "no_image":
            ok, err = _run_ps_clipboard(_CLIPBOARD_PS_WPF, dest)
        if not ok and err in ("no_image", "save_failed"):
            ok, err = _clipboard_via_pillow(dest)
    else:
        ok, err = _clipboard_via_pillow(dest)
        if not ok:
            ok, err = _clipboard_via_desktop_tools(dest)

    if not ok:
        if err in ("no_image", "no_pillow"):
            return None, _no_image_hint()
        if err == "save_failed":
            return None, "Clipboard save failed."
        return None, f"Could not read clipboard image: {err}"

    if dest.stat().st_size > MAX_IMAGE_BYTES:
        dest.unlink(missing_ok=True)
        return None, "Clipboard image too large."
    return dest, None


# Pre-0.3.1 name (Windows-only then); kept for callers outside this package.
save_clipboard_image_windows = save_clipboard_image


def _data_url(image_path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(image_path))
    if not mime or not mime.startswith("image/"):
        mime = "image/png"
    raw = image_path.read_bytes()
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("Image exceeds size limit.")
    b64 = base64.standard_b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def build_user_content(text: str, image_paths: list[Path]) -> str | list[dict[str, Any]]:
    if not image_paths:
        return text
    parts: list[dict[str, Any]] = [{"type": "text", "text": text or "(see attached image)"}]
    for img in image_paths:
        parts.append(
            {
                "type": "image_url",
                "image_url": {"url": _data_url(img.resolve())},
            }
        )
    return parts
