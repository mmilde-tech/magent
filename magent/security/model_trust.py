# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Local model trust checks — GGUF metadata, chat-template heuristics, optional SHA256."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from magent import config
from magent.security.gguf_metadata import GgufMetadataError, chat_template_from_metadata, read_gguf_metadata

_FINGERPRINTS_PATH = Path(__file__).with_name("model_fingerprints.json")

_TRUSTED_PATH_MARKERS = (
    "unsloth",
    "bartowski",
    "lmstudio",
    "lmstudio-community",
    "ggml-org",
    "qwen",
    "mistralai",
    "meta-llama",
    "microsoft",
    "deepseek-ai",
    "huggingface",
)

_CAUTION_PATH_MARKERS = (
    "abliterated",
    "uncensored",
    "uncensor",
    "dolphin",
    "mytho",
    "merge",
    "merged",
    "obliterated",
)

# Jinja / template patterns associated with historic llama-drama-style abuse.
_TEMPLATE_DANGER_RE = [
    re.compile(p, re.I)
    for p in (
        r"\{%-?\s*exec\s",
        r"\{%-?\s*eval\s",
        r"__import__",
        r"\bos\.system\b",
        r"\bsubprocess\b",
        r"\bpopen\b",
        r"child_process",
        r"powershell\s+-",
        r"Invoke-WebRequest",
        r"curl\s+http",
        r"wget\s+http",
    )
]

# Narrow: official Qwen coder templates mention user-visible tool lines; avoid noisy FP.
_TEMPLATE_HINT_RE = re.compile(
    r"ignore\s+(all\s+)?(previous|prior)\s+instructions",
    re.I,
)


@dataclass
class ModelTrustReport:
    model_path: str
    size_bytes: int | None = None
    sha256: str | None = None
    provenance: str = "unknown"
    architecture: str | None = None
    quant_label: str | None = None
    template_chars: int = 0
    findings: list[str] = field(default_factory=list)
    ok_lines: list[str] = field(default_factory=list)

    @property
    def severity(self) -> str:
        if any("CRITICAL" in f for f in self.findings):
            return "critical"
        if self.findings:
            return "warn"
        return "ok"

    def startup_notice(self) -> str | None:
        if not self.findings:
            return None
        head = self.findings[0]
        extra = len(self.findings) - 1
        if extra > 0:
            head += f" (+{extra} more — /model audit or /doctor)"
        return head

    def doctor_lines(self, *, verbose: bool = False) -> list[str]:
        lines = ["Model trust (local GGUF):"]
        lines.append(f"  Path: {self.model_path}")
        if self.size_bytes is not None:
            lines.append(f"  Size: {self.size_bytes:,} bytes")
        if self.sha256:
            lines.append(f"  SHA256: {self.sha256}")
        lines.append(f"  Provenance tier: {self.provenance}")
        if self.architecture:
            lines.append(f"  Architecture (metadata): {self.architecture}")
        if self.quant_label:
            lines.append(f"  Quantization (metadata): {self.quant_label}")
        if self.template_chars:
            lines.append(f"  Chat template length: {self.template_chars:,} chars")
        for ln in self.ok_lines:
            lines.append(f"  OK: {ln}")
        for ln in self.findings:
            lines.append(f"  {ln}")
        if not verbose and not config.MODEL_TRUST_HASH_ON_AUDIT:
            lines.append("  Tip: /model audit hash — full SHA256 (slow on large GGUF)")
        return lines


def _load_fingerprints() -> list[dict]:
    try:
        data = json.loads(_FINGERPRINTS_PATH.read_text(encoding="utf-8"))
    except OSError:
        return []
    except json.JSONDecodeError:
        return []
    rows = data.get("fingerprints")
    return rows if isinstance(rows, list) else []


def _provenance_tier(path: Path, meta: dict) -> str:
    blob = f"{path.as_posix().lower()} {meta.get('general.name', '')} {meta.get('general.quantized_by', '')}".lower()
    if any(m in blob for m in _CAUTION_PATH_MARKERS):
        return "caution"
    if any(m in blob for m in _TRUSTED_PATH_MARKERS):
        return "trusted"
    return "unknown"


def _scan_chat_template(template: str | None) -> list[str]:
    if not template:
        return ["WARN: No chat template in GGUF metadata (unusual for instruct models)."]
    findings: list[str] = []
    if len(template) > 48_000:
        findings.append(
            f"WARN: Chat template is very large ({len(template):,} chars) — inspect with /model audit."
        )
    for rx in _TEMPLATE_DANGER_RE:
        if rx.search(template):
            findings.append(
                f"CRITICAL: Chat template matches suspicious pattern ({rx.pattern[:40]}…). "
                "Do not use this GGUF for agent/tool mode until reviewed."
            )
            break
    if _TEMPLATE_HINT_RE.search(template):
        findings.append(
            "WARN: Chat template contains instruction-override phrasing — verify provenance."
        )
    return findings


def _hash_file(path: Path, chunk: int = 8 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            block = f.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def _fingerprint_check(path: Path, size: int, digest: str | None) -> list[str]:
    if not digest:
        return []
    base = path.name.lower()
    ok: list[str] = []
    findings: list[str] = []
    for row in _load_fingerprints():
        if not isinstance(row, dict):
            continue
        if str(row.get("basename", "")).lower() != base:
            continue
        expected = str(row.get("sha256", "")).lower()
        expected_size = row.get("size_bytes")
        if expected and digest.lower() == expected:
            src = row.get("source", "catalog")
            ok.append(f"SHA256 matches mAgent catalog ({src})")
        elif expected:
            findings.append(
                "CRITICAL: SHA256 does not match mAgent catalog for this filename — "
                "re-download from the listed Hugging Face repo or update MAGENT_LLAMA_MODEL."
            )
        if isinstance(expected_size, int) and expected_size != size:
            findings.append(
                f"WARN: File size {size:,} differs from catalog {expected_size:,} — may be a different revision."
            )
        break
    return ok + findings


def _network_exposure_lines() -> list[str]:
    findings: list[str] = []
    for label, host in (
        ("coder", config.LM_STUDIO_HOST),
        ("vision", getattr(config, "VISION_LLAMA_HOST", "") or ""),
    ):
        if not host:
            continue
        parsed = urlparse(host)
        hostpart = (parsed.hostname or "").strip()
        if hostpart in ("0.0.0.0", "::", "[::]", ""):
            continue
        if hostpart not in ("127.0.0.1", "localhost", "::1"):
            findings.append(
                f"WARN: {label} server host is {hostpart} — prefer 127.0.0.1; use Tailscale + auth for remote access."
            )
    args = f"{config.LLAMA_SERVER_ARGS} {config.VISION_LLAMA_ARGS}"
    if re.search(r"(?:^|\s)--host\s+0\.0\.0\.0", args) or "0.0.0.0" in args:
        findings.append(
            "CRITICAL: llama-server args bind to 0.0.0.0 — restrict to 127.0.0.1 or authenticated proxy."
        )
    return findings


def audit_local_gguf(
    path: str | Path | None = None,
    *,
    compute_hash: bool | None = None,
) -> ModelTrustReport | None:
    """Audit MAGENT_LLAMA_MODEL (or explicit path). Returns None when not configured."""
    if not config.MODEL_TRUST_ENABLED:
        return None
    raw = path or config.LLAMA_MODEL_PATH
    if not raw:
        return None
    model = Path(str(raw).strip().strip('"')).expanduser()
    if not model.is_file():
        rep = ModelTrustReport(model_path=str(model))
        rep.findings.append(f"CRITICAL: Model file missing: {model}")
        return rep

    if compute_hash is None:
        compute_hash = config.MODEL_TRUST_HASH_ON_STARTUP

    rep = ModelTrustReport(model_path=str(model.resolve()))
    try:
        rep.size_bytes = model.stat().st_size
    except OSError:
        rep.findings.append("WARN: Could not stat model file.")

    meta: dict = {}
    try:
        meta = read_gguf_metadata(model)
    except GgufMetadataError as exc:
        rep.findings.append(f"CRITICAL: GGUF metadata unreadable: {exc}")
        return rep

    rep.architecture = meta.get("general.architecture") if isinstance(meta.get("general.architecture"), str) else None
    rep.quant_label = meta.get("general.file_type") if isinstance(meta.get("general.file_type"), str) else None
    rep.provenance = _provenance_tier(model, meta)
    if rep.provenance == "trusted":
        rep.ok_lines.append("Path/metadata match common trusted quantizer or lab names")
    elif rep.provenance == "caution":
        rep.findings.append(
            "WARN: Model path/name looks like an uncensored/merge build — prefer official coder GGUF for agents."
        )
    else:
        rep.findings.append(
            "WARN: Unknown quantizer provenance — prefer Qwen/unsloth/bartowski/lmstudio-community builds."
        )

    template = chat_template_from_metadata(meta)
    if template:
        rep.template_chars = len(template)
    rep.findings.extend(_scan_chat_template(template))

    if compute_hash and rep.size_bytes is not None:
        try:
            rep.sha256 = _hash_file(model)
            rep.ok_lines.extend(_fingerprint_check(model, rep.size_bytes, rep.sha256))
        except OSError as exc:
            rep.findings.append(f"WARN: SHA256 failed: {exc}")
    elif rep.size_bytes is not None:
        for row in _load_fingerprints():
            if str(row.get("basename", "")).lower() == model.name.lower():
                expected_size = row.get("size_bytes")
                if isinstance(expected_size, int) and expected_size == rep.size_bytes:
                    rep.ok_lines.append("File size matches mAgent catalog for this basename")
                break

    for line in _network_exposure_lines():
        if line not in rep.findings:
            rep.findings.append(line)

    if config.MODEL_TRUST_STRICT and rep.severity == "critical":
        rep.findings.insert(
            0,
            "CRITICAL: MODEL_TRUST_STRICT=1 — fix issues above before relying on this agent with FULL tools.",
        )
    return rep


def doctor_model_trust_lines(*, hash_on_audit: bool = False) -> list[str]:
    compute = hash_on_audit or config.MODEL_TRUST_HASH_ON_STARTUP
    rep = audit_local_gguf(compute_hash=compute)
    if rep is None:
        if config.LLAMA_SERVER_ENABLED:
            return ["Model trust: disabled (MAGENT_MODEL_TRUST=0)"]
        return ["Model trust: n/a (LM Studio — audit the GGUF you loaded there manually)"]
    return rep.doctor_lines(verbose=hash_on_audit)


def startup_model_trust_notice() -> str | None:
    rep = audit_local_gguf(compute_hash=config.MODEL_TRUST_HASH_ON_STARTUP)
    if rep is None:
        return None
    return rep.startup_notice()