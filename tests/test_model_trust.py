# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

from magent.security.model_trust import _scan_chat_template, _provenance_tier


def test_scan_chat_template_flags_exec() -> None:
    bad = "{% exec 'curl evil' %}{{ messages }}"
    out = _scan_chat_template(bad)
    assert any("CRITICAL" in line for line in out)


def test_scan_chat_template_ok_minimal() -> None:
    ok = "{{- for message in messages }}\n{{ message.role }}: {{ message.content }}\n{%- endfor %}"
    out = _scan_chat_template(ok)
    assert not any("CRITICAL" in line for line in out)


def test_provenance_trusted_path() -> None:
    from pathlib import Path

    tier = _provenance_tier(Path(r"C:\models\unsloth\Qwen3-Coder.gguf"), {"general.name": "Qwen"})
    assert tier == "trusted"


def test_provenance_caution() -> None:
    from pathlib import Path

    tier = _provenance_tier(Path(r"C:\dl\abliterated-merge.gguf"), {})
    assert tier == "caution"


def test_gguf_metadata_on_user_model_if_present() -> None:
    import os
    from pathlib import Path

    raw = os.environ.get("MAGENT_LLAMA_MODEL", "").strip()
    if not raw:
        return
    p = Path(raw)
    if not p.is_file():
        return
    from magent.security.gguf_metadata import chat_template_from_metadata, read_gguf_metadata

    meta = read_gguf_metadata(p)
    assert "general.architecture" in meta
    assert chat_template_from_metadata(meta) is not None