# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Desktop integration: clipboard text, clipboard images, opening files and URLs."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from magent import platform as _plat
from magent.platform.process import no_window_kwargs


def _clipboard_write_cmd() -> list[str] | None:
    if _plat.is_windows():
        return ["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value $input"]
    if _plat.is_macos():
        return ["pbcopy"]
    if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
        return ["wl-copy"]
    if shutil.which("xclip"):
        return ["xclip", "-selection", "clipboard"]
    if shutil.which("xsel"):
        return ["xsel", "--clipboard", "--input"]
    return None


def copy_text(text: str) -> bool:
    """Put ``text`` on the system clipboard. False when no clipboard tool is available."""
    cmd = _clipboard_write_cmd()
    if not cmd:
        return False
    try:
        subprocess.run(
            cmd,
            input=text,
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=10,
            check=True,
            **no_window_kwargs(),
        )
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def clipboard_image_to_file(dest_dir: Path | None = None) -> Path | None:
    """Save an image on the clipboard as PNG and return its path (None when there is no image)."""
    out_dir = dest_dir or Path(tempfile.gettempdir())
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"magent-clipboard-{os.getpid()}.png"
    try:
        from PIL import ImageGrab  # Windows + macOS; Linux needs wl-paste / xclip

        img = ImageGrab.grabclipboard()
        if img is not None and hasattr(img, "save"):
            img.save(out, "PNG")
            return out
    except Exception:
        pass
    if _plat.is_linux():
        for cmd in (["wl-paste", "--type", "image/png"], ["xclip", "-selection", "clipboard", "-t", "image/png", "-o"]):
            if not shutil.which(cmd[0]):
                continue
            try:
                data = subprocess.run(cmd, capture_output=True, timeout=10).stdout
            except (OSError, subprocess.SubprocessError):
                continue
            if data.startswith(b"\x89PNG"):
                out.write_bytes(data)
                return out
    return None


def screenshot_shortcut() -> str:
    """Keys that copy a screen region to the clipboard on this OS (for user hints)."""
    if _plat.is_windows():
        return "Win+Shift+S"
    if _plat.is_macos():
        return "Cmd+Ctrl+Shift+4"
    return "your screenshot tool's copy option"


def example_image_path() -> str:
    if _plat.is_windows():
        return "C:\\path\\file.png"
    return "~/Pictures/file.png"


def open_path(target: str) -> bool:
    """Open a file, folder or URL with the user's default app."""
    try:
        if _plat.is_windows():
            os.startfile(target)  # type: ignore[attr-defined]
        elif _plat.is_macos():
            subprocess.Popen(["open", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.Popen(["xdg-open", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False
