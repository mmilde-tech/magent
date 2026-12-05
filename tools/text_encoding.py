# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

_BINARY_SAMPLE = 8192
_FALLBACK_ENCODINGS = ("cp1252", "iso-8859-1")


@dataclass(frozen=True)
class DecodedText:
    text: str
    encoding: str
    had_bom: bool = False


@dataclass(frozen=True)
class TextReadFailure:
    reason: str
    binary: bool = False


def _is_likely_binary(data: bytes) -> bool:
    if not data:
        return False
    sample = data[:_BINARY_SAMPLE]
    if b"\x00" in sample:
        return True
    textish = 0
    for b in sample:
        if b in (9, 10, 13) or 32 <= b <= 126 or b >= 0xA0:
            textish += 1
    return textish / len(sample) < 0.85


def decode_text_bytes(data: bytes) -> DecodedText | TextReadFailure:
    if _is_likely_binary(data):
        return TextReadFailure(
            "File looks binary (NUL bytes or non-text content). "
            "read_file/edit_file only support text files.",
            binary=True,
        )
    had_bom = data.startswith(b"\xef\xbb\xbf")
    if had_bom:
        try:
            return DecodedText(
                data.decode("utf-8-sig"), encoding="utf-8-sig", had_bom=True
            )
        except UnicodeDecodeError:
            pass
    try:
        return DecodedText(data.decode("utf-8"), encoding="utf-8")
    except UnicodeDecodeError:
        pass
    for enc in _FALLBACK_ENCODINGS:
        try:
            return DecodedText(data.decode(enc), encoding=enc)
        except UnicodeDecodeError:
            continue
    return TextReadFailure(
        "Could not decode file as text (not UTF-8). "
        "Convert to UTF-8 outside the agent or avoid editing this path.",
        binary=False,
    )


def read_workspace_text_file(path: Path) -> DecodedText | TextReadFailure:
    try:
        data = path.read_bytes()
    except OSError as e:
        return TextReadFailure(str(e))
    return decode_text_bytes(data)


def encoding_for_new_file() -> str:
    return "utf-8"