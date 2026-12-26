# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""``magent setup`` — get a working local model on Windows, macOS or Linux in one command.

1. Look at the machine (RAM, GPU, Apple Silicon).
2. Find llama-server (PATH / Homebrew / earlier setup) or download the matching official llama.cpp build.
3. Pick a coder model that fits the memory (or use one the user has) and download it.
4. Write ``config.toml`` so plain ``magent`` starts everything — no environment variables needed.

Every download is SHA-256 checked. ``--yes`` accepts the recommendations without questions.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

from magent import paths
from magent.core import llama_install, model_recommend, user_config
from magent.core.downloads import DownloadError, ProgressFn, progress_printer
from magent.platform import display_name
from magent.platform.env import user_env
from magent.platform.hardware import Hardware, probe
from magent.platform.process import no_window_kwargs


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="magent setup", description="Set up a local AI model for mAgent.")
    p.add_argument("-y", "--yes", action="store_true", help="accept the recommendations, ask nothing")
    p.add_argument("--model", default="", help="auto | 3b | 7b | 30b | path to a .gguf file")
    p.add_argument("--llama-server", default="", help="use this llama-server instead of downloading one")
    p.add_argument("--variant", default="", help="llama.cpp build, e.g. win-cuda, win-vulkan, linux-cpu")
    p.add_argument("--models-dir", default="", help="where model files are stored")
    p.add_argument("--no-download", action="store_true", help="never download; only use what is installed")
    p.add_argument("--ctx", type=int, default=0, help="context size (tokens) for llama-server")
    return p


class _Asker:
    """Questions and output of one setup run. The terminal default prints; Desktop passes its own ``say`` and
    ``progress`` (``run(argv, say=..., progress=...)``) and always runs with ``--yes``."""

    def __init__(
        self,
        assume_yes: bool,
        say: Callable[[str], None] | None = None,
        progress: Callable[[], ProgressFn] | None = None,
    ) -> None:
        self.assume_yes = assume_yes or say is not None or not sys.stdin.isatty()
        self.say = say or print
        self.progress = progress or progress_printer

    def yes(self, question: str, default: bool = True) -> bool:
        if self.assume_yes:
            return default
        hint = "[Y/n]" if default else "[y/N]"
        ans = input(f"{question} {hint} ").strip().lower()
        return default if not ans else ans.startswith("y")

    def text(self, question: str, default: str = "") -> str:
        if self.assume_yes:
            return default
        ans = input(f"{question} ").strip().strip('"').strip("'")
        return ans or default


def _from_config_file(env_name: str) -> str:
    cfg = paths.user_config_file()
    if not cfg.is_file():
        return ""
    try:
        return user_config.env_from_config(user_config.load(cfg)).get(env_name, "")
    except Exception:
        return ""


def _configured(env_name: str) -> str:
    """Value from env / setx, else from an earlier setup's config.toml."""
    return user_env(env_name) or _from_config_file(env_name)


def _llama_version(exe: Path) -> str:
    try:
        out = subprocess.run(
            [str(exe), "--version"], capture_output=True, text=True, timeout=30, **no_window_kwargs()
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return f"error: {exc}"
    text = (out.stdout + out.stderr).strip().splitlines()
    line = next((ln for ln in text if ln.lower().startswith("version")), text[0] if text else "")
    return line.strip()


def _homebrew_hint() -> str:
    return (
        "No official llama.cpp download fits this machine. Install it with Homebrew:\n"
        "    brew install llama.cpp\n"
        "then run `magent setup` again."
    )


def find_llama_server(args: argparse.Namespace, hw: Hardware, ask: _Asker) -> Path | None:
    if args.llama_server:
        exe = Path(args.llama_server).expanduser()
        return exe if exe.is_file() else None
    configured = "" if args.variant else _configured("MAGENT_LLAMA_SERVER")
    if configured and Path(configured).is_file():
        ask.say(f"  Found llama-server from your settings: {configured}")
        if ask.yes("  Keep using it?"):
            return Path(configured)
    on_path = None if args.variant else shutil.which("llama-server")
    if on_path:
        ask.say(f"  Found llama-server on PATH: {on_path}")
        if ask.yes("  Use it?"):
            return Path(on_path)
    if args.no_download:
        return None
    variant = args.variant or llama_install.choose_variant(hw)
    if not variant:
        ask.say(_homebrew_hint())
        return None
    if not ask.yes(f"  Download the official llama.cpp build '{variant}' from GitHub?"):
        return None
    dest = paths.user_data_dir() / "llama"
    return llama_install.install(variant, dest, say=lambda m: ask.say(f"  {m}"), progress=ask.progress())


def choose_model(args: argparse.Namespace, hw: Hardware, ask: _Asker) -> tuple[Path | None, model_recommend.ModelChoice | None]:
    raw = args.model.strip()
    if raw and raw.lower() not in ("auto",) and not model_recommend.by_key(raw):
        p = Path(raw).expanduser()
        return (p if p.is_file() else None), None
    configured = _configured("MAGENT_LLAMA_MODEL")
    if not raw and configured and Path(configured).is_file():
        ask.say(f"  Found a model in your settings: {configured}")
        if ask.yes("  Keep using it?"):
            return Path(configured), None
    rec = model_recommend.by_key(raw) if raw and raw.lower() != "auto" else model_recommend.recommend(hw)
    ask.say("  Models that work with mAgent (Q4, from Hugging Face):")
    for m in model_recommend.CATALOG:
        mark = "  <- recommended for this computer" if m.key == rec.key else ""
        ask.say(f"    {m.key:>4}  {m.label:<22} {m.size_mib / 1024:5.1f} GB  needs ~{m.min_ram_gib or 8} GB RAM  {mark}")
    pick = ask.text(
        f"  Model to use [{rec.key}] (or a path to your own .gguf file):", rec.key
    )
    chosen = model_recommend.by_key(pick)
    if chosen is None:
        p = Path(pick).expanduser()
        return (p if p.is_file() else None), None
    models_dir = Path(args.models_dir).expanduser() if args.models_dir else paths.user_data_dir() / "models"
    for existing in (models_dir / chosen.filename,):
        if existing.is_file() and existing.stat().st_size >= chosen.size_mib * 1048576 * 0.99:
            return existing, chosen
    if args.no_download:
        return None, chosen
    if not ask.yes(f"  Download {chosen.label} ({chosen.size_mib / 1024:.1f} GB) to {models_dir}?"):
        return None, chosen
    path = model_recommend.download_model(
        chosen, models_dir, say=lambda m: ask.say(f"  {m}"), progress=ask.progress()
    )
    return path, chosen


def _ask_internet(ask: _Asker) -> None:
    """Internet switch, asked once (kept when already chosen; ``--yes`` keeps the default: ask)."""
    from magent.security import internet

    if internet.source() == "config.toml" or ask.assume_yes:
        ask.say(f"  {internet.status_line()}")
        return
    ask.say(
        "\n  May mAgent use the internet (web search, git push/pull, downloads)?\n"
        "    off - private: nothing goes online, cloud models are not used\n"
        "    ask - asks you before each online action (recommended)\n"
        "    on  - searches and git fetch/pull freely; push and installs still ask"
    )
    choice = ask.text("  Internet [off/ask/on, default ask]:", internet.DEFAULT).lower()
    if choice not in internet.MODES:
        choice = internet.DEFAULT
    internet.set_mode(choice)
    ask.say(f"  {internet.status_line()}  (change any time: /internet)")


def run(
    argv: list[str] | None = None,
    *,
    say: Callable[[str], None] | None = None,
    progress: Callable[[], ProgressFn] | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    ask = _Asker(args.yes, say, progress)
    ask.say(f"mAgent setup - {display_name()}\n")
    hw = probe()
    ask.say(f"[1/4] This computer: {hw.summary()}\n")

    ask.say("[2/4] llama-server (runs the AI model on this computer)")
    try:
        server = find_llama_server(args, hw, ask)
    except (DownloadError, OSError) as exc:
        ask.say(f"  Could not get llama-server: {exc}")
        return 1
    if server is None:
        ask.say("  No llama-server - setup cannot continue. Use --llama-server PATH or allow the download.")
        return 1
    ask.say(f"  Using {server}  ({_llama_version(server)})\n")

    ask.say("[3/4] AI model")
    try:
        model, choice = choose_model(args, hw, ask)
    except (DownloadError, OSError) as exc:
        ask.say(f"  Model download failed: {exc}\n  Run `magent setup` again to continue the download.")
        return 1
    if model is None:
        ask.say("  No model selected - setup cannot continue.")
        return 1
    ask.say(f"  Using {model}\n")

    ask.say("[4/4] Saving settings")
    llama = {
        "server": str(server.resolve()),
        "model": str(model.resolve()),
        "args": model_recommend.llama_args(hw, choice, ctx=args.ctx or None),
    }
    cfg = paths.user_config_file()
    user_config.save(
        cfg,
        llama,
        comment="Written by `magent setup`. Environment variables (MAGENT_*) override these values.\n"
        "Run `magent setup` again to change the model, or edit this file.",
    )
    ask.say(f"  Wrote {cfg}")
    _ask_internet(ask)
    try:
        default_name = str((user_config.load(cfg).get("default") or {}).get("provider") or "local")
    except Exception:
        default_name = "local"
    if default_name != "local":
        ask.say(f"  Note: your default provider is '{default_name}'. Switch with:  magent provider use local")
    keys = {"MAGENT_LLAMA_SERVER": "server", "MAGENT_LLAMA_MODEL": "model", "MAGENT_LLAMA_ARGS": "args"}
    overrides = [name for name, key in keys.items() if user_env(name) and user_env(name) != llama[key]]
    if overrides:
        ask.say(
            "  Note: these environment variables are set and take precedence over config.toml: "
            + ", ".join(overrides)
        )
    ask.say(
        "\nDone. Open a terminal in your project folder and run:\n"
        "    magent\n"
        "The first start loads the model (can take a minute). `magent doctor` checks the setup."
    )
    return 0
