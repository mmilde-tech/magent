# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Read GGUF metadata (KV section only — no tensor payload)."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

GGUF_MAGIC = 0x46554747  # b"GGUF"
_GGUF_TYPE_UINT8 = 0
_GGUF_TYPE_INT8 = 1
_GGUF_TYPE_UINT16 = 2
_GGUF_TYPE_INT16 = 3
_GGUF_TYPE_UINT32 = 4
_GGUF_TYPE_INT32 = 5
_GGUF_TYPE_FLOAT32 = 6
_GGUF_TYPE_BOOL = 7
_GGUF_TYPE_STRING = 8
_GGUF_TYPE_ARRAY = 9
_GGUF_TYPE_UINT64 = 10
_GGUF_TYPE_INT64 = 11
_GGUF_TYPE_FLOAT64 = 12


class GgufMetadataError(ValueError):
    pass


def _read_string(f) -> str:
    raw = f.read(8)
    if len(raw) < 8:
        raise GgufMetadataError("Unexpected EOF reading string length")
    (n,) = struct.unpack("<Q", raw)
    data = f.read(n)
    if len(data) < n:
        raise GgufMetadataError("Unexpected EOF reading string body")
    return data.decode("utf-8", errors="replace")


def _read_value(f, vtype: int) -> Any:
    if vtype == _GGUF_TYPE_UINT8:
        return struct.unpack("<B", f.read(1))[0]
    if vtype == _GGUF_TYPE_INT8:
        return struct.unpack("<b", f.read(1))[0]
    if vtype == _GGUF_TYPE_UINT16:
        return struct.unpack("<H", f.read(2))[0]
    if vtype == _GGUF_TYPE_INT16:
        return struct.unpack("<h", f.read(2))[0]
    if vtype == _GGUF_TYPE_UINT32:
        return struct.unpack("<I", f.read(4))[0]
    if vtype == _GGUF_TYPE_INT32:
        return struct.unpack("<i", f.read(4))[0]
    if vtype == _GGUF_TYPE_FLOAT32:
        return struct.unpack("<f", f.read(4))[0]
    if vtype == _GGUF_TYPE_BOOL:
        return bool(struct.unpack("<B", f.read(1))[0])
    if vtype == _GGUF_TYPE_STRING:
        return _read_string(f)
    if vtype == _GGUF_TYPE_UINT64:
        return struct.unpack("<Q", f.read(8))[0]
    if vtype == _GGUF_TYPE_INT64:
        return struct.unpack("<q", f.read(8))[0]
    if vtype == _GGUF_TYPE_FLOAT64:
        return struct.unpack("<d", f.read(8))[0]
    if vtype == _GGUF_TYPE_ARRAY:
        etype_raw = f.read(4)
        count_raw = f.read(8)
        if len(etype_raw) < 4 or len(count_raw) < 8:
            raise GgufMetadataError("Unexpected EOF reading array header")
        (etype,) = struct.unpack("<I", etype_raw)
        (count,) = struct.unpack("<Q", count_raw)
        if count > 10_000_000:
            raise GgufMetadataError(f"Refusing oversized GGUF array ({count} elements)")
        return [_read_value(f, etype) for _ in range(count)]
    raise GgufMetadataError(f"Unsupported GGUF value type {vtype}")


def read_gguf_metadata(path: Path, *, max_kv: int = 512) -> dict[str, Any]:
    """Return metadata key/value pairs embedded in a GGUF file."""
    path = Path(path)
    if not path.is_file():
        raise GgufMetadataError(f"Not a file: {path}")
    out: dict[str, Any] = {}
    with path.open("rb") as f:
        header = f.read(24)
        if len(header) < 24:
            raise GgufMetadataError("File too small for GGUF header")
        magic, version, _tensor_count, kv_count = struct.unpack("<IIQQ", header)
        if magic != GGUF_MAGIC:
            raise GgufMetadataError("Not a GGUF file (bad magic)")
        if version not in (2, 3):
            raise GgufMetadataError(f"Unsupported GGUF version {version}")
        if kv_count > max_kv:
            raise GgufMetadataError(f"Too many metadata keys ({kv_count})")
        for _ in range(kv_count):
            key = _read_string(f)
            vtype_raw = f.read(4)
            if len(vtype_raw) < 4:
                raise GgufMetadataError("Unexpected EOF reading value type")
            (vtype,) = struct.unpack("<I", vtype_raw)
            out[key] = _read_value(f, vtype)
    return out


def chat_template_from_metadata(meta: dict[str, Any]) -> str | None:
    """Pick the chat template string from common GGUF metadata keys."""
    for key in (
        "tokenizer.chat.template",
        "tokenizer.chat_template",
        "chat_template",
        "chat.template",
    ):
        val = meta.get(key)
        if isinstance(val, str) and val.strip():
            return val
    for key, val in meta.items():
        if "chat" in key.lower() and "template" in key.lower() and isinstance(val, str) and val.strip():
            return val
    return None