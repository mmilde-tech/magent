# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Which coder model fits this machine, and where to download it (Hugging Face, SHA-256 checked)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from magent.core.downloads import DownloadError, ProgressFn, download, http_json
from magent.platform.hardware import Hardware


@dataclass(frozen=True)
class ModelChoice:
    key: str
    label: str
    repo: str
    filename: str
    size_mib: int
    min_ram_gib: int  # system RAM (or unified memory on Apple Silicon) needed to run it well
    ctx: int  # context window mAgent asks llama-server for
    note: str = ""

    @property
    def url(self) -> str:
        return f"https://huggingface.co/{self.repo}/resolve/main/{self.filename}"


# Smallest first. Sizes from the Hugging Face file listing (Q4_K_M quantization).
CATALOG: tuple[ModelChoice, ...] = (
    ModelChoice(
        "3b", "Qwen2.5-Coder-3B", "unsloth/Qwen2.5-Coder-3B-Instruct-GGUF",
        "Qwen2.5-Coder-3B-Instruct-Q4_K_M.gguf", 1841, 0, 16384,
        note="small and fast; fine for simple edits, weak on bigger tasks",
    ),
    ModelChoice(
        "7b", "Qwen2.5-Coder-7B", "unsloth/Qwen2.5-Coder-7B-Instruct-GGUF",
        "Qwen2.5-Coder-7B-Instruct-Q4_K_M.gguf", 4466, 12, 32768,
        note="good balance for 16 GB machines",
    ),
    ModelChoice(
        "30b", "Qwen3-Coder-30B-A3B", "unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF",
        "Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf", 17697, 24, 32768,
        note="strongest; a mixture-of-experts model that runs well even with a small GPU",
    ),
)


def by_key(key: str) -> ModelChoice | None:
    return next((m for m in CATALOG if m.key == key.lower()), None)


def usable_memory_gib(hw: Hardware) -> float:
    """Memory a local model can use. Apple Silicon: unified RAM minus room for macOS and apps."""
    if hw.unified_memory:
        return hw.ram_gib * 0.75
    return hw.ram_gib


def recommend(hw: Hardware) -> ModelChoice:
    mem = usable_memory_gib(hw)
    best = CATALOG[0]
    for choice in CATALOG:
        if mem >= choice.min_ram_gib:
            best = choice
    return best


def context_for(hw: Hardware, choice: ModelChoice) -> int:
    """Larger context when memory clearly allows it (KV cache is q8, ~50 KB/token on 30B MoE)."""
    if usable_memory_gib(hw) >= 48 and choice.ctx >= 32768:
        return 65536
    return choice.ctx


def llama_args(hw: Hardware, choice: ModelChoice | None, *, ctx: int | None = None) -> str:
    """Launch args for llama-server. GPU layers / MoE placement are left to llama.cpp's --fit."""
    c = ctx or (context_for(hw, choice) if choice else 32768)
    return (
        f"--jinja -c {c} -fa auto -ctk q8_0 -ctv q8_0 "
        "--top-p 0.8 --top-k 20 --repeat-penalty 1.05"
    )


def remote_sha256(choice: ModelChoice) -> str:
    """SHA-256 of the file from the Hugging Face API ("" when unavailable → size check only)."""
    try:
        data = http_json(f"https://huggingface.co/api/models/{choice.repo}/tree/main")
    except Exception:
        return ""
    if not isinstance(data, list):
        return ""
    for f in data:
        if isinstance(f, dict) and f.get("path") == choice.filename:
            lfs = f.get("lfs") or {}
            return str(lfs.get("oid") or "")
    return ""


def download_model(
    choice: ModelChoice,
    models_dir: Path,
    *,
    say: Callable[[str], None] = print,
    progress: ProgressFn | None = None,
) -> Path:
    dest = models_dir / choice.filename
    if dest.is_file() and dest.stat().st_size >= choice.size_mib * 1048576 * 0.99:
        say(f"{choice.label} is already downloaded: {dest}")
        return dest
    sha = remote_sha256(choice)
    say(f"Downloading {choice.label} ({choice.size_mib / 1024:.1f} GB) - this can take a while; "
        "you can stop and re-run setup, it continues where it stopped.")
    try:
        return download(choice.url, dest, sha256=sha, progress=progress)
    except DownloadError:
        raise
    except OSError as exc:
        raise DownloadError(f"Download failed: {exc}") from exc
