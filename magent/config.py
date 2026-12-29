# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Application configuration (local-only; no cloud APIs).

Maintainability: avoid adding new MAGENT_* flags unless strictly necessary (flag freeze per Review 12).
Prefer changing defaults or small focused modules over new env switches.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from magent import paths as _paths
from magent.platform.env import user_env as _user_env
from magent.__about__ import __version__  # noqa: F401 — Desktop reports it as core_version

# Bundled data (starter skills, grammars, bridge scripts, fingerprints).
PACKAGE_DIR = Path(__file__).resolve().parent
# Install folder: the git checkout / kit folder (holds .venv, models/, run.bat). For a pip install this is
# site-packages, so nothing user-owned may be written here unless kit mode says so.
APP_DIR = PACKAGE_DIR.parent

from magent.core.kit_config import apply_kit_environment

_KIT = apply_kit_environment(APP_DIR)

# Per-user config.toml from `magent setup` (below env, setx and kit; above built-in defaults).
from magent.core import user_config as _user_config

USER_CONFIG = _user_config.apply(_paths.user_config_file())

# Global agent state (settings, MCP config/auth, model catalog, global memory) — see magent/paths.py.
AGENT_STATE_DIR = _paths.resolve_agent_state_dir(APP_DIR, kit_mode=_KIT.kit_root is not None)
if not os.environ.get("MAGENT_AGENT_STATE_DIR"):
    _paths.migrate_install_state(_paths.install_state_dir(APP_DIR), AGENT_STATE_DIR)
# sessions/, backups/, logs/ live under STATE_DIR (default: AGENT_STATE_DIR).
STATE_DIR = (
    Path(os.environ["MAGENT_STATE_DIR"])
    if os.environ.get("MAGENT_STATE_DIR")
    else AGENT_STATE_DIR
)

# Optional llama.cpp server that mAgent starts itself (one terminal, no LM Studio).
LLAMA_SERVER_EXE = os.environ.get("MAGENT_LLAMA_SERVER", "").strip().strip('"')
LLAMA_MODEL_PATH = os.environ.get("MAGENT_LLAMA_MODEL", "").strip().strip('"')
# MAGENT_POWER_PROFILE=1 → larger context + step budget when env vars are unset (32 GB RAM class).
_POWER_PROFILE = os.environ.get("MAGENT_POWER_PROFILE", "").lower() in ("1", "true", "yes", "high", "max")
_LOW_MEMORY_PROFILE = os.environ.get("MAGENT_LOW_MEMORY", "").lower() in (
    "1",
    "true",
    "yes",
    "low",
)
if _POWER_PROFILE:
    _DEFAULT_LLAMA_CTX = "65536"
elif _LOW_MEMORY_PROFILE:
    _DEFAULT_LLAMA_CTX = "24576"
else:
    _DEFAULT_LLAMA_CTX = "49152"
_DEFAULT_LLAMA_SAMPLING = (
    f"--top-p {os.environ.get('MAGENT_LLM_TOP_P', '0.8')} "
    f"--top-k {os.environ.get('MAGENT_LLM_TOP_K', '20')} "
    f"--repeat-penalty {os.environ.get('MAGENT_LLM_REPEAT_PENALTY', '1.05')}"
)
LLAMA_SERVER_ARGS = os.environ.get(
    "MAGENT_LLAMA_ARGS",
    # No -ngl / --n-cpu-moe: llama.cpp's --fit (default on) places layers and MoE experts to fit this
    # machine's GPU/RAM, so the default is right on a 4 GB GPU, a 24 GB GPU and Apple Silicon alike.
    # --load-mode none: with mmap + CPU-offloaded experts the weights end up in RAM twice.
    f"--jinja --load-mode none -c {_DEFAULT_LLAMA_CTX} "
    f"-fa auto -ctk q8_0 -ctv q8_0 {_DEFAULT_LLAMA_SAMPLING}",
)
LLAMA_START_TIMEOUT_SEC = int(os.environ.get("MAGENT_LLAMA_START_TIMEOUT_SEC", "300"))
# Context checkpoint spacing passed to llama-server (when it supports --checkpoint-min-step and
# MAGENT_LLAMA_ARGS does not set it). Hybrid/SWA models reuse the prompt cache only from a
# checkpoint; llama.cpp's default of 8192 makes early steps re-read the whole prompt. 0 = off.
LLAMA_CHECKPOINT_MIN_STEP = int(os.environ.get("MAGENT_LLAMA_CHECKPOINT_MIN_STEP", "2048"))
LLAMA_SERVER_ENABLED = bool(LLAMA_SERVER_EXE and LLAMA_MODEL_PATH)
# Quit mAgent / Desktop → stop llama-server on configured :8080 / :8081 (set 0 to leave models loaded).
LLAMA_STOP_ON_QUIT = os.environ.get("MAGENT_STOP_LLAMA_ON_QUIT", "1").lower() in (
    "1",
    "true",
    "yes",
)
MODEL_SERVER_NAME = "llama-server" if LLAMA_SERVER_ENABLED else "LM Studio"


def model_loaded_suffix(*, loaded: bool) -> str:
    if LLAMA_SERVER_ENABLED:
        return " (ready on llama-server)" if loaded else " (alias on llama-server)"
    return " (loaded in LM Studio)" if loaded else " (will load on first request)"


def model_list_help_line() -> str:
    if LLAMA_SERVER_ENABLED:
        return (
            "Use `/model 2` or `/model qwen` to switch alias · "
            "`/model sync` = match llama-server · change GGUF with MAGENT_LLAMA_MODEL"
        )
    return (
        "Use `/model 2` or `/model qwen` to switch · "
        "`/model sync` = match LM Studio's loaded model"
    )


def model_sync_empty_message() -> str:
    if LLAMA_SERVER_ENABLED:
        return "No model alias on llama-server. Use `/model <name>` or check `/serverlog`."
    return "No model is loaded in LM Studio. Use `/model <name>` to choose one."


def model_sync_switch_hint() -> str:
    if LLAMA_SERVER_ENABLED:
        return (
            "If a task is still running, press Esc before changing MAGENT_LLAMA_MODEL "
            "or restarting llama-server."
        )
    return (
        "If a task is still running, press Esc to stop it before switching models in LM Studio."
    )


def model_preload_suffix(*, success: bool, error: str = "") -> str:
    if LLAMA_SERVER_ENABLED:
        return " (llama-server)" if success else (f" (note: {error})" if error else "")
    return " (loaded in LM Studio)" if success else (f" (could not pre-load: {error})" if error else "")


LM_STUDIO_HOST = os.environ.get(
    "MAGENT_LM_STUDIO_HOST",
    "http://127.0.0.1:8080" if LLAMA_SERVER_ENABLED else "http://127.0.0.1:1234",
).rstrip("/")
LM_STUDIO_BASE_URL = f"{LM_STUDIO_HOST}/v1"
LM_STUDIO_API_KEY = os.environ.get("MAGENT_LM_STUDIO_API_KEY", "local-agent")

VISION_LLAMA_ARGS = os.environ.get(
    "MAGENT_VISION_LLAMA_ARGS",
    "--jinja -c 4096 -ngl 20",
)
VISION_LLAMA_START_TIMEOUT_SEC = int(
    os.environ.get("MAGENT_VISION_LLAMA_START_TIMEOUT_SEC", str(LLAMA_START_TIMEOUT_SEC))
)
VISION_LLAMA_HOST = os.environ.get("MAGENT_VISION_LLAMA_HOST", "http://127.0.0.1:8081").rstrip("/")
VISION_DESCRIBE_MAX_EDGE = int(os.environ.get("MAGENT_VISION_DESCRIBE_MAX_EDGE", "1280"))
# Cap text injected after vision bridge so coder context stays smaller on 4GB GPUs.
VISION_SUMMARY_MAX_CHARS = int(os.environ.get("MAGENT_VISION_SUMMARY_MAX_CHARS", "2800"))
# Recreate turns need a region-by-region spec, not a short caption.
VISION_RECREATE_SUMMARY_MAX_CHARS = int(
    os.environ.get("MAGENT_VISION_RECREATE_SUMMARY_MAX_CHARS", "12000")
)
VISUAL_RECREATE_REGION_CROPS = os.environ.get("MAGENT_VISUAL_RECREATE_CROPS", "1").lower() not in (
    "0",
    "false",
    "no",
)
VISUAL_RECREATE_COMPARE_PASSES = int(os.environ.get("MAGENT_VISUAL_RECREATE_COMPARE_PASSES", "3"))

# Second llama-server for a VLM + vision bridge targets (refreshed at startup; see refresh_vision_settings).
VISION_LLAMA_MODEL_PATH = ""
VISION_LLAMA_MMPROJ = ""
VISION_LLAMA_ENABLED = False
VISION_MODEL_ID = ""
VISION_LM_HOST = ""
VISION_LM_BASE_URL = LM_STUDIO_BASE_URL


def _windows_user_env(name: str) -> str:
    """Process env, else the Windows user profile (setx values a running process has not seen yet)."""
    return _user_env(name)


def refresh_llama_server_settings() -> None:
    """Re-read MAGENT_LLAMA_* / LM host (process env + Windows user profile for GUI children)."""
    global LLAMA_SERVER_EXE, LLAMA_MODEL_PATH, LLAMA_SERVER_ENABLED, MODEL_SERVER_NAME
    global LM_STUDIO_HOST, LM_STUDIO_BASE_URL, LLAMA_SERVER_ARGS

    exe = (
        os.environ.get("MAGENT_LLAMA_SERVER", "").strip().strip('"')
        or _windows_user_env("MAGENT_LLAMA_SERVER")
    )
    model = (
        os.environ.get("MAGENT_LLAMA_MODEL", "").strip().strip('"')
        or _windows_user_env("MAGENT_LLAMA_MODEL")
    )
    if exe:
        os.environ.setdefault("MAGENT_LLAMA_SERVER", exe)
    if model:
        os.environ.setdefault("MAGENT_LLAMA_MODEL", model)

    LLAMA_SERVER_EXE = exe
    LLAMA_MODEL_PATH = model
    LLAMA_SERVER_ENABLED = bool(LLAMA_SERVER_EXE and LLAMA_MODEL_PATH)
    MODEL_SERVER_NAME = "llama-server" if LLAMA_SERVER_ENABLED else "LM Studio"

    args = (
        os.environ.get("MAGENT_LLAMA_ARGS", "").strip()
        or _windows_user_env("MAGENT_LLAMA_ARGS")
    )
    if args:
        LLAMA_SERVER_ARGS = args

    host = (
        os.environ.get("MAGENT_LLM_STUDIO_HOST", "").strip().rstrip("/")
        or os.environ.get("MAGENT_LM_STUDIO_HOST", "").strip().rstrip("/")
        or _windows_user_env("MAGENT_LM_STUDIO_HOST")
        or _windows_user_env("MAGENT_LLM_STUDIO_HOST")
    )
    if not host:
        host = "http://127.0.0.1:8080" if LLAMA_SERVER_ENABLED else "http://127.0.0.1:1234"
    LM_STUDIO_HOST = host
    LM_STUDIO_BASE_URL = f"{LM_STUDIO_HOST}/v1"


def reload_user_config() -> None:
    """Re-read config.toml after `magent setup` wrote it in this process (Desktop first-run setup).

    Values the previous config.toml put into the environment are replaced; values set by env / setx / kit
    still win.
    """
    global USER_CONFIG
    for name, value in USER_CONFIG.applied.items():
        if os.environ.get(name) == value:
            del os.environ[name]
    USER_CONFIG = _user_config.apply(_paths.user_config_file())
    refresh_llama_server_settings()
    refresh_vision_settings()


def needs_setup() -> bool:
    """True when no local model is configured and no other OpenAI-compatible server was chosen."""
    if LLAMA_SERVER_ENABLED:
        return False
    return not (
        os.environ.get("MAGENT_LM_STUDIO_HOST", "").strip()
        or os.environ.get("MAGENT_LLM_STUDIO_HOST", "").strip()
        or _windows_user_env("MAGENT_LM_STUDIO_HOST")
    )


def refresh_vision_settings() -> None:
    """Re-read MAGENT_VISION_* (process env + Windows user profile)."""
    refresh_llama_server_settings()
    global VISION_LLAMA_MODEL_PATH, VISION_LLAMA_MMPROJ, VISION_LLAMA_ENABLED
    global VISION_MODEL_ID, VISION_LM_HOST, VISION_LM_BASE_URL

    VISION_LLAMA_MODEL_PATH = (
        os.environ.get("MAGENT_VISION_LLAMA_MODEL", "").strip().strip('"')
        or _windows_user_env("MAGENT_VISION_LLAMA_MODEL")
    )
    mmproj = (
        os.environ.get("MAGENT_VISION_MMPROJ", "").strip().strip('"')
        or _windows_user_env("MAGENT_VISION_MMPROJ")
    )
    if not mmproj and VISION_LLAMA_MODEL_PATH:
        candidate = Path(VISION_LLAMA_MODEL_PATH).parent / "mmproj-model-f16.gguf"
        if candidate.is_file():
            mmproj = str(candidate)
    VISION_LLAMA_MMPROJ = mmproj
    llama_exe = LLAMA_SERVER_EXE or _windows_user_env("MAGENT_LLAMA_SERVER")
    VISION_LLAMA_ENABLED = bool(
        llama_exe
        and VISION_LLAMA_MODEL_PATH
        and VISION_LLAMA_MMPROJ
        and Path(VISION_LLAMA_MMPROJ).is_file()
    )

    explicit_id = (
        os.environ.get("MAGENT_VISION_MODEL_ID", "").strip()
        or _windows_user_env("MAGENT_VISION_MODEL_ID")
    )
    if explicit_id:
        VISION_MODEL_ID = explicit_id
    elif VISION_LLAMA_MODEL_PATH:
        VISION_MODEL_ID = Path(VISION_LLAMA_MODEL_PATH).stem.lower()
    else:
        VISION_MODEL_ID = ""

    host = (
        os.environ.get("MAGENT_VISION_LM_HOST", "").strip().rstrip("/")
        or _windows_user_env("MAGENT_VISION_LM_HOST")
    )
    if not host and (VISION_LLAMA_ENABLED or VISION_LLAMA_MODEL_PATH):
        host = VISION_LLAMA_HOST
    VISION_LM_HOST = host
    VISION_LM_BASE_URL = f"{VISION_LM_HOST}/v1" if VISION_LM_HOST else LM_STUDIO_BASE_URL


refresh_vision_settings()

# Context window: chars cap (default) or optional token override; tool blobs shrink before message drops.
CONTEXT_LIMIT_CHARS = int(os.environ.get("MAGENT_CONTEXT_LIMIT_CHARS", "120000"))
CONTEXT_LIMIT_TOKENS: int | None = (
    int(os.environ["MAGENT_CONTEXT_LIMIT_TOKENS"]) if os.environ.get("MAGENT_CONTEXT_LIMIT_TOKENS") else None
)
CONTEXT_TOOL_RESULT_MAX_CHARS = int(os.environ.get("MAGENT_CONTEXT_TOOL_RESULT_MAX_CHARS", "8000"))
# Older tool results / tool-call arguments (full-file edit_file dumps) shrink first.
CONTEXT_STALE_TOOL_MAX_CHARS = 1800
CONTEXT_TOOL_CALL_ARG_MAX_CHARS = 1200
# Headroom for tool schemas + server overhead when sizing chat from loaded n_ctx.
CONTEXT_RESERVE_TOKENS = int(os.environ.get("MAGENT_CONTEXT_RESERVE_TOKENS", "2560"))
# Optional cap on chat history only (overrides auto math from llama/LM Studio n_ctx).
PROMPT_BUDGET_TOKENS: int | None = (
    int(os.environ["MAGENT_PROMPT_BUDGET_TOKENS"])
    if os.environ.get("MAGENT_PROMPT_BUDGET_TOKENS")
    else None
)
CONTEXT_WARN_RATIO = 0.85
# When history exceeds the limit, trim down to this fraction so the next steps only append.
CONTEXT_TRIM_TARGET_RATIO = 0.65
# LLM summary of droppable turns before mechanical drop (near context limit).
LLM_CONTEXT_COMPACT_ENABLED = os.environ.get("MAGENT_LLM_CONTEXT_COMPACT", "1").lower() in (
    "1",
    "true",
    "yes",
)
LLM_CONTEXT_COMPACT_MIN_UNITS = int(os.environ.get("MAGENT_LLM_CONTEXT_COMPACT_MIN_UNITS", "2"))
LLM_CONTEXT_COMPACT_KEEP_RECENT = int(
    os.environ.get("MAGENT_LLM_CONTEXT_COMPACT_KEEP_RECENT", "3")
)
LLM_CONTEXT_COMPACT_COOLDOWN_SEC = float(
    os.environ.get("MAGENT_LLM_CONTEXT_COMPACT_COOLDOWN_SEC", "90")
)
LLM_CONTEXT_COMPACT_INPUT_MAX_CHARS = int(
    os.environ.get("MAGENT_LLM_CONTEXT_COMPACT_INPUT_MAX_CHARS", "28000")
)
LLM_CONTEXT_COMPACT_OUTPUT_MAX_CHARS = int(
    os.environ.get("MAGENT_LLM_CONTEXT_COMPACT_OUTPUT_MAX_CHARS", "6000")
)

# FULL permission: confirm every run_terminal unless user allowed exact command this session.
SHELL_CONFIRM_EVERY = os.environ.get("MAGENT_SHELL_CONFIRM_EVERY", "1").lower() not in ("0", "false", "no")

# Local GGUF trust audit (metadata + optional SHA256) — see security/model_trust.py
MODEL_TRUST_ENABLED = os.environ.get("MAGENT_MODEL_TRUST", "1").lower() not in ("0", "false", "no")
MODEL_TRUST_HASH_ON_STARTUP = os.environ.get("MAGENT_MODEL_TRUST_HASH", "0").lower() in (
    "1",
    "true",
    "yes",
)
MODEL_TRUST_HASH_ON_AUDIT = os.environ.get("MAGENT_MODEL_TRUST_HASH_AUDIT", "1").lower() not in (
    "0",
    "false",
    "no",
)
MODEL_TRUST_STRICT = os.environ.get("MAGENT_MODEL_TRUST_STRICT", "0").lower() in ("1", "true", "yes")

# run_terminal: block/warn on curl+wget+secrets patterns (see security/shell_exfil.py).
SHELL_EXFIL_GUARD = os.environ.get("MAGENT_SHELL_EXFIL_GUARD", "1").lower() not in ("0", "false", "no")

# Append static-web rules to system prompt only when workspace has index.html (shorter prompt otherwise).
SYSTEM_PROMPT_WEB_RULES = True

LLM_TIMEOUT_SEC = int(os.environ.get("MAGENT_LLM_TIMEOUT_SEC", "900"))
# Max chars of file body returned from read_file (keeps next LM Studio call responsive).
TOOL_READ_FILE_MAX_CHARS = int(os.environ.get("MAGENT_READ_FILE_MAX_CHARS", "12000"))
# Keep newest N backup timestamp folders per workspace; older dirs are pruned on write.
BACKUP_RETENTION_DIRS = int(os.environ.get("MAGENT_BACKUP_RETENTION", "120"))
# Reply cap when the loaded context is large (core/llm_limits.py scales it to a quarter of context).
LLM_MAX_TOKENS = int(os.environ.get("MAGENT_LLM_MAX_TOKENS", "16384"))
# Reply cap when the server does not report its context size.
LLM_MAX_TOKENS_UNKNOWN_CTX = int(os.environ.get("MAGENT_LLM_MAX_TOKENS", "8192"))
LLM_TEMPERATURE = float(os.environ.get("MAGENT_LLM_TEMPERATURE", "0.3"))
LLM_TOP_P: float | None = (
    float(os.environ["MAGENT_LLM_TOP_P"]) if os.environ.get("MAGENT_LLM_TOP_P") else None
)
LLM_TOP_K: int | None = (
    int(os.environ["MAGENT_LLM_TOP_K"]) if os.environ.get("MAGENT_LLM_TOP_K") else None
)
LLM_REPEAT_PENALTY: float | None = (
    float(os.environ["MAGENT_LLM_REPEAT_PENALTY"])
    if os.environ.get("MAGENT_LLM_REPEAT_PENALTY")
    else None
)
# Transient HTTP retries for chat.completions (connection reset, timeouts, 5xx).
LLM_HTTP_RETRY_COUNT = int(os.environ.get("MAGENT_LLM_HTTP_RETRIES", "3"))
LLM_HTTP_RETRY_BASE_SEC = float(os.environ.get("MAGENT_LLM_HTTP_RETRY_BASE_SEC", "1.5"))
# Model-specific prompt add-ons and optional temperature override (see core/model_profiles.py).
MODEL_PROFILES_ENABLED = os.environ.get("MAGENT_MODEL_PROFILES", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Relaxed whitespace matching for edit_file when exact old_string fails (local LLMs).
EDIT_FILE_RELAXED_MATCH = os.environ.get("MAGENT_EDIT_FILE_RELAXED", "1").lower() in (
    "1",
    "true",
    "yes",
)
# Off: no relaxed whitespace edit_file on .py/.yaml/.yml (indentation-sensitive).
EDIT_RELAXED_INDENT_SAFE = os.environ.get("MAGENT_EDIT_RELAXED_INDENT_SAFE", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Fuzzy closest-block hints when old_string is missing (see core/edit_fuzzy_match.py).
EDIT_FUZZY_HINT = os.environ.get("MAGENT_EDIT_FUZZY_HINT", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Compact tool schemas in the model prompt (shorter descriptions; see tool_schema_compact.py).
TOOL_SCHEMA_COMPACT = os.environ.get("MAGENT_TOOL_SCHEMA_COMPACT", "1").lower() not in (
    "0",
    "false",
    "no",
)
TOOL_SCHEMA_MAX_DESC = int(os.environ.get("MAGENT_TOOL_SCHEMA_MAX_DESC", "120"))
# Warn in doctor/log when estimated tool-schema tokens exceed this (rough chars/4).
TOOL_SCHEMA_TOKEN_BUDGET_WARN = int(os.environ.get("MAGENT_TOOL_SCHEMA_TOKEN_BUDGET_WARN", "3050"))
# Auto-apply edit when one block scores >= 0.9 (guarded for Python/YAML).
EDIT_FUZZY_AUTO = os.environ.get("MAGENT_EDIT_FUZZY_AUTO", "0").lower() not in (
    "0",
    "false",
    "no",
)
# Refuse apply_patch hunks without enough matching context (no remove-anchor-minimal).
PATCH_STRICT_ANCHOR = os.environ.get("MAGENT_PATCH_STRICT", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Local models often emit one giant multi-hunk patch that never matches — split instead.
APPLY_PATCH_MAX_HUNKS = int(os.environ.get("MAGENT_APPLY_PATCH_MAX_HUNKS", "6"))
# Experimental: strict JSON tool schemas (MAGENT_LLM_JSON_TOOLS=1). LM Studio support varies.
LLM_JSON_TOOLS_EXPERIMENTAL = os.environ.get("MAGENT_LLM_JSON_TOOLS", "0").lower() in (
    "1",
    "true",
    "yes",
)
# Stream completions into the status bar + chat (falls back if LM Studio rejects stream+tools).
LLM_STREAM_RESPONSE = True
# Live output token estimate / LM Studio usage in the activity bar (Claude Code–style).
LLM_SHOW_STREAM_TOKENS = True
# Ask LM Studio for usage in the final stream chunk when supported.
LLM_STREAM_INCLUDE_USAGE = True
# How often to append a "still working" line while waiting (status bar updates every 4s).
ACTIVITY_HEARTBEAT_LOG_SEC = 20
# Append live model text to the output log while streaming (status bar still updates every tick).
STREAM_PREVIEW_LOG_INTERVAL_SEC = float(
    os.environ.get("MAGENT_STREAM_PREVIEW_LOG_INTERVAL_SEC", "2.0")
)
# Live status while the model streams (not the full chat bubble).
LIVE_PREVIEW_MAX_CHARS = int(os.environ.get("MAGENT_LIVE_PREVIEW_MAX_CHARS", "120"))
STREAM_PREVIEW_LOG_MAX_CHARS = int(
    os.environ.get("MAGENT_STREAM_PREVIEW_LOG_MAX_CHARS", "360")
)
# Runtime + `/verbose` / ui_settings; when True, activity log shows much more streaming text.
STREAM_VERBOSE = os.environ.get("MAGENT_STREAM_VERBOSE", "1").lower() in (
    "1",
    "true",
    "yes",
)
STREAM_VERBOSE_LOG_MAX_CHARS = int(
    os.environ.get("MAGENT_STREAM_VERBOSE_LOG_MAX_CHARS", "8000")
)
# Legacy cap — verbose mode no longer mirrors model text in the activity bar (chat log only).
STREAM_VERBOSE_STATUS_MAX_CHARS = int(
    os.environ.get("MAGENT_STREAM_VERBOSE_STATUS_MAX_CHARS", "2000")
)
MAX_AGENT_ITERATIONS = int(os.environ.get("MAGENT_MAX_AGENT_ITERATIONS", "50" if _POWER_PROFILE else "40"))
# Read/explore-only turns (Agent mode, no /ask): cap steps so explore cannot burn the full edit budget.
MAX_READ_TURN_ITERATIONS = int(
    os.environ.get("MAGENT_MAX_READ_TURN_ITERATIONS", "24" if _POWER_PROFILE else "20")
)
# Single surgical edits (e.g. remove one CSS property) — stop expanding scope.
MAX_MINIMAL_EDIT_ITERATIONS = int(os.environ.get("MAGENT_MAX_MINIMAL_EDIT_ITERATIONS", "12"))
# Footer/header/flex layout prompts — avoid 28-step "web repair" loops on cosmetic CSS.
MAX_LAYOUT_EDIT_ITERATIONS = int(
    os.environ.get("MAGENT_MAX_LAYOUT_EDIT_ITERATIONS", "12")
)
MAX_UI_FEATURE_ITERATIONS = int(
    os.environ.get("MAGENT_MAX_UI_FEATURE_ITERATIONS", "18")
)
# Fix/repair on existing HTML/CSS/JS — smaller budget than full greenfield turns.
MAX_WEB_REPAIR_ITERATIONS = int(os.environ.get("MAGENT_MAX_WEB_REPAIR_ITERATIONS", "28"))
# Surgical visual edits (colors/contrast/backgrounds on named UI) — avoid 40-step smoke spirals.
MAX_CONTRAST_EDIT_ITERATIONS = int(os.environ.get("MAGENT_MAX_CONTRAST_EDIT_ITERATIONS", "14"))
# First whole-file read of a longer file returns its outline instead of the text (0 = off).
READ_OUTLINE_OVER_LINES = int(os.environ.get("MAGENT_READ_OUTLINE_OVER_LINES", "250"))
# One request may run this many passes, each with a fresh context, while saved issues are open.
FIX_PASSES = int(os.environ.get("MAGENT_FIX_PASSES", "4"))
# Warn/stop when read_file hits the same path this many times in one turn.
READ_SAME_PATH_WARN = int(os.environ.get("MAGENT_READ_SAME_PATH_WARN", "3"))
# On read-before-edit block, attach first lines of the file to the tool error (helps local models).
READ_BEFORE_EDIT_AUTO_PEEK = os.environ.get("MAGENT_READ_BEFORE_EDIT_AUTO_PEEK", "1").lower() in (
    "1",
    "true",
    "yes",
)
# On block (no read this turn), register disk read and run the edit — avoids a wasted model step.
READ_BEFORE_EDIT_AUTO_SATISFY = os.environ.get("MAGENT_READ_BEFORE_EDIT_AUTO_SATISFY", "1").lower() in (
    "1",
    "true",
    "yes",
)
# Pre-register paths the user named in their message (edit intent) before the first tool call.
READ_BEFORE_EDIT_PREFETCH_NAMED = os.environ.get("MAGENT_READ_BEFORE_EDIT_PREFETCH_NAMED", "1").lower() in (
    "1",
    "true",
    "yes",
)
# Warn in the activity bar when a turn is running low on tool steps.
TURN_BUDGET_WARN_RATIO = float(os.environ.get("MAGENT_TURN_BUDGET_WARN_RATIO", "0.7"))
# Textual UI: max prompts waiting while a turn is in progress (0 = reject new prompts).
MAX_QUEUED_PROMPTS = 3
# When busy, show Interrupt vs Queue dialog (False = auto-queue like before).
PROMPT_BUSY_CHOICE_DIALOG = True
# Textual sidebar width (character columns) — drag the split rail to resize.
TEXTUAL_SIDEBAR_WIDTH = 40
TEXTUAL_SIDEBAR_WIDTH_MIN = 24
TEXTUAL_SIDEBAR_WIDTH_MAX = 76
# Off by default — bootstrap shows the UI immediately; use /project analyze or run.bat --analyze.
AUTO_ANALYZE_ON_START = os.environ.get("MAGENT_AUTO_ANALYZE", "0").lower() in (
    "1",
    "true",
    "yes",
)

# Warn in status bar when streaming write_file tool JSON exceeds this many chars (0 = off).
WRITE_FILE_STREAM_WARN_CHARS = int(os.environ.get("MAGENT_WRITE_FILE_STREAM_WARN_CHARS", "6000"))
# During streaming, warn once path is known if the target file on disk is at least this large.
WRITE_FILE_EXISTING_STREAM_WARN_BYTES = int(
    os.environ.get("MAGENT_WRITE_FILE_EXISTING_STREAM_WARN_BYTES", "8192")
)
# Reject whole-file write_file when the existing file is this large and content looks incomplete.
WRITE_FILE_EXISTING_DISCOURAGE_BYTES = int(
    os.environ.get("MAGENT_WRITE_FILE_EXISTING_DISCOURAGE_BYTES", "8192")
)
WRITE_FILE_EXISTING_MIN_CONTENT_RATIO = float(
    os.environ.get("MAGENT_WRITE_FILE_EXISTING_MIN_CONTENT_RATIO", "0.9")
)
# Collapse giant tool-call arguments in session history after cancel/fail/interrupt.
CONTEXT_ABORTED_TOOL_ARG_MAX_CHARS = int(
    os.environ.get("MAGENT_CONTEXT_ABORTED_TOOL_ARG_MAX_CHARS", "25000")
)
# Optional live tool-calling probe during /doctor (extra HTTP call to llama/LM Studio).
DOCTOR_TOOL_CALLING_SMOKE = os.environ.get("MAGENT_DOCTOR_TOOL_SMOKE", "1").lower() not in (
    "0",
    "false",
    "no",
)
DOCTOR_TOOL_CALLING_TIMEOUT_SEC = int(os.environ.get("MAGENT_DOCTOR_TOOL_SMOKE_TIMEOUT", "90"))

# Phase A: block turn completion until edited files pass validate_syntax (when a checker exists).
SYNTAX_GATE_ENABLED = True
SYNTAX_GATE_MAX_RETRIES = 4
# After edits or at syntax gate: strip duplicate CSS rules locally (no extra LLM step).
SYNTAX_GATE_AUTO_FIX_CSS_DUPLICATES = os.environ.get(
    "MAGENT_SYNTAX_AUTO_FIX_CSS_DUPLICATES", "1"
).lower() in ("1", "true", "yes")
# If True, valid=null (missing Node/tsc/PyYAML, etc.) also blocks completion.
SYNTAX_GATE_STRICT_UNKNOWN = False
# When .ts/.tsx were edited and tsconfig exists, run tsc --noEmit before finishing.
TYPECHECK_GATE_ENABLED = os.environ.get("MAGENT_TYPECHECK_GATE", "1").lower() not in (
    "0",
    "false",
    "no",
)
TYPECHECK_GATE_MAX_RETRIES = int(os.environ.get("MAGENT_TYPECHECK_GATE_MAX_RETRIES", "2"))
# When eslint config exists, run eslint on touched JS/TS during the syntax gate.
ESLINT_GATE_ENABLED = os.environ.get("MAGENT_ESLINT_GATE", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Optional: confirm each write_file / edit_file / apply_patch with a dry-run diff first.
EDIT_PREVIEW_ENABLED = os.environ.get("MAGENT_EDIT_PREVIEW", "0").lower() in (
    "1",
    "true",
    "yes",
)

# Show unified diff in the chat log after write_file / edit_file (Cursor-style +/- summary).
SHOW_EDIT_DIFF_ON_SAVE = True
MAX_EDIT_DIFF_LINES = 100

# Block "done in chat" without real tool writes; re-check paths user/agent named for fix tasks.
WORK_CLAIM_GATE_ENABLED = True
TARGET_FILE_GATE_ENABLED = True
# Require user-named paths (.html, .css, .js, …) touched and byte-changed; no UI-component presets.
DELIVERY_GATE_ENABLED = True
MAX_WORK_CLAIM_RETRIES = 4
# Block write_file/edit_file until read_file on the same path this turn (new files exempt).
READ_BEFORE_EDIT_ENABLED = True
READ_STALE_GUARD_ENABLED = os.environ.get("MAGENT_READ_STALE_GUARD", "1").lower() not in (
    "0",
    "false",
    "no",
)
READ_BEFORE_EDIT_ALLOW_CREATE = True
# After edits, fail the turn if any touched file was never read_file'd (safety net).
READ_BEFORE_EDIT_GATE_ON_COMPLETE = True
# Cumulative unified-diff line churn per file per agent turn (0 = off). New files exempt.
MAX_EDIT_LINES_PER_FILE_PER_TURN = int(
    os.environ.get("MAGENT_MAX_EDIT_LINES_PER_FILE_PER_TURN", "300")
)
# Warn near budget (70%) before hard block; relax block when same path edited within 3 tool steps.
EDIT_LINE_BUDGET_SOFT = os.environ.get("MAGENT_EDIT_LINE_BUDGET_SOFT", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Revert write/edit/patch/replace_lines when syntax goes valid → invalid (see core/edit_syntax_transaction.py).
EDIT_REVERT_ON_SYNTAX_REGRESSION = os.environ.get(
    "MAGENT_EDIT_REVERT_ON_SYNTAX_REGRESSION", "1"
).lower() not in ("0", "false", "no")
# After web-surface edits, probe index.html JS vs turn-start baseline (brief 2.3).
EDIT_JS_PROBE_BASELINE = os.environ.get("MAGENT_EDIT_JS_PROBE_BASELINE", "1").lower() not in (
    "0",
    "false",
    "no",
)
EDIT_JS_PROBE_AFTER_WRITE = os.environ.get("MAGENT_EDIT_JS_PROBE_AFTER_WRITE", "1").lower() not in (
    "0",
    "false",
    "no",
)
EDIT_REVERT_ON_JS_REGRESSION = os.environ.get(
    "MAGENT_EDIT_REVERT_ON_JS_REGRESSION", "1"
).lower() not in ("0", "false", "no")
EDIT_JS_PROBE_MAX_PER_TURN = int(os.environ.get("MAGENT_EDIT_JS_PROBE_MAX_PER_TURN", "8"))
# Snapshot gate failures at turn start; only nudge the model on new failures (see core/turn_baseline.py).
GATE_BASELINE_ENABLED = os.environ.get("MAGENT_GATE_BASELINE", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Run project tests at ACT turn start; block done if a passing test regressed (by test id).
TEST_REGRESSION_GATE_ENABLED = os.environ.get("MAGENT_TEST_REGRESSION_GATE", "1").lower() not in (
    "0",
    "false",
    "no",
)
TEST_REGRESSION_TIMEOUT_SEC = int(os.environ.get("MAGENT_TEST_REGRESSION_TIMEOUT", "180"))
TEST_REGRESSION_GATE_MAX_RETRIES = int(
    os.environ.get("MAGENT_TEST_REGRESSION_GATE_MAX_RETRIES", "2")
)
TEST_REGRESSION_BASELINE_CACHE = os.environ.get(
    "MAGENT_TEST_REGRESSION_BASELINE_CACHE", "1"
).lower() not in ("0", "false", "no")
# Pin latest read_file/read_block per path during context trim (edit reliability).
CONTEXT_PIN_READS_ENABLED = os.environ.get("MAGENT_CONTEXT_PIN_READS", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Hybrid thinking models (Qwen4): think on planning/recovery steps, not routine tool calls.
ADAPTIVE_THINKING_ENABLED = os.environ.get("MAGENT_ADAPTIVE_THINKING", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Structured report_issues + fix-plan focus for fix turns.
FIX_PLAN_ENABLED = os.environ.get("MAGENT_FIX_PLAN", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Lower temperature during tool-calling edit turns.
EDIT_TURN_TEMPERATURE = float(os.environ.get("MAGENT_EDIT_TURN_TEMPERATURE", "0.12"))
EDIT_TURN_TEMPERATURE_ENABLED = os.environ.get("MAGENT_EDIT_TURN_TEMP_ENABLED", "1").lower() not in (
    "0",
    "false",
    "no",
)
# After harness edits in the mAgent repo, run edit-repair plumbing evals before finishing the turn.
EDIT_EVALS_AUTO_PLUMBING = os.environ.get("MAGENT_EDIT_EVALS_AUTO_PLUMBING", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Legacy: block on any auto-verify failure (prefer the scoped flags below).
EDIT_EVALS_AUTO_STRICT = os.environ.get("MAGENT_EDIT_EVALS_AUTO_STRICT", "0").lower() in (
    "1",
    "true",
    "yes",
)
# User projects: block "done" when touched files still fail validate_syntax (default on).
EDIT_EVALS_AUTO_BLOCK_WORKSPACE_SYNTAX = os.environ.get(
    "MAGENT_EDIT_EVALS_AUTO_BLOCK_WORKSPACE_SYNTAX", "1"
).lower() not in ("0", "false", "no")
# mAgent repo harness edits: block when fixture plumbing fails (default on).
EDIT_EVALS_AUTO_STRICT_HARNESS = os.environ.get(
    "MAGENT_EDIT_EVALS_AUTO_STRICT_HARNESS", "1"
).lower() not in ("0", "false", "no")
# User projects: pytest failure after edit — warn only (do not block turn).
EDIT_EVALS_AUTO_BLOCK_WORKSPACE_TESTS = os.environ.get(
    "MAGENT_EDIT_EVALS_AUTO_BLOCK_WORKSPACE_TESTS", "0"
).lower() in ("1", "true", "yes")
# When mAgent repo harness edits pass plumbing, refresh baselines/plumbing.json silently.
EDIT_EVALS_AUTO_WRITE_BASELINE = os.environ.get(
    "MAGENT_EDIT_EVALS_AUTO_WRITE_BASELINE", "1"
).lower() not in ("0", "false", "no")
# With run_edit_evals / /edit-evals suite on non-magent projects, run pytest when present.
EDIT_EVALS_INCLUDE_TESTS = os.environ.get("MAGENT_EDIT_EVALS_INCLUDE_TESTS", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Flag successful writes that only change comments/whitespace (do not count as progress).
EDIT_NO_PROGRESS_ENABLED = os.environ.get("MAGENT_EDIT_NO_PROGRESS", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Aider-style ranked repo map (tool + optional auto-inject on fix turns).
REPO_MAP_ENABLED = os.environ.get("MAGENT_REPO_MAP", "1").lower() not in (
    "0",
    "false",
    "no",
)
REPO_MAP_AUTO_INJECT = os.environ.get("MAGENT_REPO_MAP_AUTO", "1").lower() not in (
    "0",
    "false",
    "no",
)
REPO_MAP_MAX_CHARS = int(os.environ.get("MAGENT_REPO_MAP_MAX_CHARS", "5500"))
REPO_MAP_MAX_FILES = int(os.environ.get("MAGENT_REPO_MAP_MAX_FILES", "12"))
# Opt-in: git commit touched files after a successful turn (Aider-style snapshots).
GIT_AUTO_SNAPSHOT = os.environ.get("MAGENT_GIT_AUTO_SNAPSHOT", "0").lower() in (
    "1",
    "true",
    "yes",
)
# MCP servers (docs/MCP.md). On by default: nothing runs until a server is configured, and
# servers defined by a project file need the user's approval first.
MCP_ENABLED = os.environ.get("MAGENT_MCP", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Tools offered to the model across all servers (each schema costs context).
MCP_MAX_TOOLS = int(os.environ.get("MAGENT_MCP_MAX_TOOLS", "32"))
# How long a turn waits for servers that are still starting.
MCP_STARTUP_WAIT_SEC = int(os.environ.get("MAGENT_MCP_STARTUP_WAIT_SEC", "15"))
MCP_CONFIRM = os.environ.get("MAGENT_MCP_CONFIRM", "1").lower() not in (
    "0",
    "false",
    "no",
)
MCP_AUTO_APPROVE_ALL = os.environ.get("MAGENT_MCP_AUTO_APPROVE_ALL", "0").lower() in (
    "1",
    "true",
    "yes",
)
MCP_STATUS_TOOL = os.environ.get("MAGENT_MCP_STATUS_TOOL", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Phase 3: EDIT vs EXPLORE harness (iteration caps + compact prompts).
HARNESS_SIMPLE_MODES = os.environ.get("MAGENT_HARNESS_SIMPLE_MODES", "1").lower() not in (
    "0",
    "false",
    "no",
)
# When set, keyword "review/explain" alone does not force read-only tool turns (ask mode still read-only).
TRUST_MODEL_INTENT = os.environ.get("MAGENT_TRUST_MODEL_INTENT", "0").lower() in (
    "1",
    "true",
    "yes",
)
COMPACT_SYSTEM_PROMPT = os.environ.get("MAGENT_COMPACT_SYSTEM_PROMPT", "1").lower() not in (
    "0",
    "false",
    "no",
)
# When compact prompt is on, omit long inline web rules (use skills instead).
SYSTEM_PROMPT_WEB_INLINE = os.environ.get("MAGENT_SYSTEM_PROMPT_WEB_INLINE", "0").lower() in (
    "1",
    "true",
    "yes",
)
# Live edit-repair runs that passed finished by step 26. One failure used 35
# steps and 18 minutes. Progress bonuses and fix plans cannot grow past this.
EDIT_ITERATION_CAP = int(os.environ.get("MAGENT_EDIT_ITERATION_CAP", "26"))
# One nudge when an edit turn is still only reading and searching.
EDIT_STRATEGY_PIVOT_AT = int(os.environ.get("MAGENT_EDIT_STRATEGY_PIVOT_AT", "15"))
MAX_HARNESS_EDIT_ITERATIONS = int(
    os.environ.get(
        "MAGENT_MAX_HARNESS_EDIT_ITERATIONS",
        str(min(MAX_AGENT_ITERATIONS, EDIT_ITERATION_CAP)),
    )
)
HARNESS_EDIT_STEPS_PER_ISSUE = int(os.environ.get("MAGENT_HARNESS_EDIT_STEPS_PER_ISSUE", "6"))
HARNESS_PROGRESS_STEP_BONUS = int(os.environ.get("MAGENT_HARNESS_PROGRESS_STEP_BONUS", "10"))
# Debug/repro scripts the model writes for itself: after this many edits to them with no change
# to project code, one nudge; after the second number the turn ends with a hand-off note (0 = off).
PROBE_LOOP_NUDGE_AT = int(os.environ.get("MAGENT_PROBE_LOOP_NUDGE_AT", "3"))
PROBE_LOOP_STOP_AT = int(os.environ.get("MAGENT_PROBE_LOOP_STOP_AT", "6"))
# Slim default tool surface (~15 tools); set MAGENT_TOOL_TIER=full to disable filtering.
TOOL_TIER = os.environ.get("MAGENT_TOOL_TIER", "").strip()
LEGACY_PATCH_TOOLS = os.environ.get("MAGENT_LEGACY_PATCH_TOOLS", "0").lower() in (
    "1",
    "true",
    "yes",
)
TOOL_SKILLS_ENABLED = os.environ.get("MAGENT_TOOL_SKILLS", "0").lower() in (
    "1",
    "true",
    "yes",
)
# Add the matching skill (its ``triggers:`` line) to a request; needs no extra tool call.
SKILLS_AUTO = os.environ.get("MAGENT_SKILLS_AUTO", "1").lower() in ("1", "true", "yes")
# Offer Anthropic's public skills (skill_catalog/anthropic.json) when a request fits one: the user approves each
# skill (once / always); ANTHROPIC_SKILLS_AUTO_APPROVE uses every fitting one without asking.
ANTHROPIC_SKILLS = os.environ.get("MAGENT_ANTHROPIC_SKILLS", "1").lower() in ("1", "true", "yes")
ANTHROPIC_SKILLS_AUTO_APPROVE = os.environ.get("MAGENT_ANTHROPIC_SKILLS_AUTO_APPROVE", "0").lower() in (
    "1",
    "true",
    "yes",
)
TOOL_BACKUPS_ENABLED = os.environ.get("MAGENT_TOOL_BACKUPS", "0").lower() in (
    "1",
    "true",
    "yes",
)
TOOL_REPO_MAP_ENABLED = os.environ.get("MAGENT_TOOL_REPO_MAP", "0").lower() in (
    "1",
    "true",
    "yes",
)
ACT_REPORT_GATE_ENABLED = os.environ.get("MAGENT_ACT_REPORT_GATE", "1").lower() not in (
    "0",
    "false",
    "no",
)
ACT_REPORT_GATE_MAX_RETRIES = int(os.environ.get("MAGENT_ACT_REPORT_GATE_MAX_RETRIES", "2"))
HARNESS_QUIET_NUDGES = os.environ.get("MAGENT_HARNESS_QUIET_NUDGES", "1").lower() not in (
    "0",
    "false",
    "no",
)

# Phase C: run .local-agent/verify.yaml hooks after syntax gate (needs FULL for shell).
VERIFY_GATE_ENABLED = True
VERIFY_GATE_MAX_RETRIES = 2
# Separate counter/limit from verify.yaml gate (web smoke used to share VERIFY_GATE_MAX_RETRIES).
WEB_SMOKE_GATE_MAX_RETRIES = int(os.environ.get("MAGENT_WEB_SMOKE_GATE_MAX_RETRIES", "2"))
# Extra tool steps after the main turn budget when step-limit smoke still wants a fix pass.
WEB_SMOKE_STEP_BONUS_ITERATIONS = int(
    os.environ.get("MAGENT_WEB_SMOKE_STEP_BONUS_ITERATIONS", "12")
)
# Extra tool steps when the turn hits its step cap but edited files still fail syntax checks.
SYNTAX_STEP_BONUS_ITERATIONS = int(
    os.environ.get("MAGENT_SYNTAX_STEP_BONUS_ITERATIONS", "12")
)
# Finish the turn when the model says done but keeps calling run_web_smoke / validate_syntax.
VERIFY_DONE_SHORT_CIRCUIT = os.environ.get("MAGENT_VERIFY_DONE_SHORT_CIRCUIT", "1").lower() in (
    "1",
    "true",
    "yes",
)
# Skip a second Playwright smoke in the same turn after smoke already passed (since last edit).
REDUNDANT_WEB_SMOKE_BLOCK = os.environ.get("MAGENT_REDUNDANT_WEB_SMOKE_BLOCK", "1").lower() in (
    "1",
    "true",
    "yes",
)
# Cap verify-only tool steps after edits (smoke/validate loops).
MAX_VERIFY_ONLY_TOOL_STEPS = int(os.environ.get("MAGENT_MAX_VERIFY_ONLY_TOOL_STEPS", "4"))
# Dedicated /smokefix agent turn step budget (contrast/theme only).
MAX_SMOKE_FIX_ITERATIONS = int(os.environ.get("MAGENT_MAX_SMOKE_FIX_ITERATIONS", "16"))
# Apply safe CSS patches before asking the model to fix smoke failures.
BUILTIN_WEB_SMOKE_AUTOFIX = os.environ.get("MAGENT_SMOKE_AUTOFIX", "1").lower() in (
    "1",
    "true",
    "yes",
)
# Keep only this many run_web_smoke tool results in session context (older ones collapse).
CONTEXT_SMOKE_TOOL_KEEP = int(os.environ.get("MAGENT_CONTEXT_SMOKE_TOOL_KEEP", "1"))
# If True, skip hooks when permission is not FULL (gate still passes). If False, block until FULL.
VERIFY_GATE_SKIP_WITHOUT_FULL = True
# If True, show Allow/Deny before verify.yaml (and blocked run_terminal) instead of only skipping.
PROMPT_FOR_FULL_SHELL = True

# Web search and other online actions follow the internet switch (off / ask / on: MAGENT_INTERNET,
# config.toml [privacy] internet, /internet — magent/security/internet.py). Backend order: SearXNG URL,
# Brave API key, `ddgs` package (no key), DuckDuckGo HTML.
WEB_SEARCH_SEARXNG_URL = os.environ.get("MAGENT_WEB_SEARCH_SEARXNG_URL", "").strip()
WEB_SEARCH_BRAVE_API_KEY = os.environ.get("MAGENT_BRAVE_API_KEY", "").strip()
WEB_SEARCH_MAX_RESULTS = int(os.environ.get("MAGENT_WEB_SEARCH_MAX_RESULTS", "5"))
# ddgs engines tried in order (first with results wins); "auto" = ddgs' random pick.
WEB_SEARCH_DDGS_BACKENDS = os.environ.get("MAGENT_WEB_SEARCH_DDGS_BACKENDS", "google,yahoo,bing,brave,mojeek,duckduckgo")
WEB_SEARCH_DDGS_TIMEOUT_SEC = int(os.environ.get("MAGENT_WEB_SEARCH_DDGS_TIMEOUT", "6"))
WEB_FETCH_MAX_CHARS = int(os.environ.get("MAGENT_WEB_FETCH_MAX_CHARS", "6000"))
WEB_SEARCH_MAX_CALLS_PER_TURN = int(os.environ.get("MAGENT_WEB_SEARCH_MAX_CALLS", "6"))

# Built-in headless browser smoke (Playwright in mAgent venv — nothing in user workspace).
BUILTIN_WEB_SMOKE_ENABLED = True
# If True and Chromium/Playwright missing, skip smoke instead of failing the turn.
BUILTIN_WEB_SMOKE_SKIP_UNAVAILABLE = True
# Save Playwright PNGs under workspace/.local-agent/smoke-captures/ after smoke (light + dark if toggle).
BUILTIN_WEB_SMOKE_SCREENSHOTS = True
# Ask the loaded model (must support vision) to judge screenshots; blocks "done" if it reports visual defects.
BUILTIN_WEB_SMOKE_VISION_REVIEW = True
# If current model is not a VLM, skip vision review instead of failing the turn.
BUILTIN_WEB_SMOKE_VISION_SKIP_NON_VLM = True
# After HTML/CSS edits, block completion when the loaded model cannot run screenshot QA.
# False by default — text models (Qwen) are not VLMs; see RELIABLE_STATIC_WEB.md.
BUILTIN_WEB_SMOKE_VISION_REQUIRED_ON_WEB_EDIT = os.environ.get(
    "MAGENT_SMOKE_VISION_REQUIRED", "0"
).lower() in ("1", "true", "yes")
# Cap wait for optional smoke vision QA (text models should skip via model_supports_vision).
BUILTIN_WEB_SMOKE_VISION_TIMEOUT_SEC = 120
# Longest side of smoke PNGs sent to the vision model (reduces VRAM/time on small GPUs).
BUILTIN_WEB_SMOKE_VISION_MAX_EDGE = 960
# Programmatic contrast checks (getComputedStyle) in light + dark after toggle.
# Default off — only when the user asks (/smokefix, contrast/WCAG in prompt, or MAGENT_WEB_SMOKE_CONTRAST=1).
BUILTIN_WEB_SMOKE_CONTRAST = os.environ.get("MAGENT_WEB_SMOKE_CONTRAST", "0").lower() in (
    "1",
    "true",
    "yes",
)
# Click #theme-toggle and run dark-mode contrast (static sites). Off = light-only smoke.
BUILTIN_WEB_SMOKE_THEME_TOGGLE = os.environ.get(
    "MAGENT_SMOKE_THEME_TOGGLE", "1"
).lower() in ("1", "true", "yes")
# Lint touched/entry HTML on disk + detect flex/grid children left as following siblings.
BUILTIN_WEB_SMOKE_DOM_LAYOUT = True
# Run optional VLM screenshot review when .html/.htm/.css was edited (not only on "visual" prompts).
BUILTIN_WEB_SMOKE_VISION_ON_WEB_EDIT = True
# Report smoke/contrast issues when the main task is done; ask before sending the model to fix.
SMOKE_GATE_ASK_BEFORE_FIX = True
# If ask is off: only auto-retry when the user message looks like a fix/theme/visual task.
SMOKE_GATE_SCOPE_STRICT = True
# Vite/Next: optional npm run dev Playwright probe (requires FULL/shell). Off by default.
BUILTIN_WEB_SMOKE_DEV_SERVER = os.environ.get("MAGENT_SMOKE_DEV_SERVER", "0").lower() in (
    "1",
    "true",
    "yes",
)
BUILTIN_WEB_SMOKE_DEV_TIMEOUT_SEC = int(os.environ.get("MAGENT_SMOKE_DEV_TIMEOUT_SEC", "50"))
# Optional `.local-agent/runtime-verify.yaml` Playwright behavioral suites (computed style, evaluate).
RUNTIME_VERIFY_GATE_ENABLED = os.environ.get("MAGENT_RUNTIME_VERIFY_GATE", "1").lower() in (
    "1",
    "true",
    "yes",
)
RUNTIME_VERIFY_GATE_MAX_RETRIES = int(
    os.environ.get("MAGENT_RUNTIME_VERIFY_GATE_MAX_RETRIES", "2")
)
RUNTIME_VERIFY_SKIP_UNAVAILABLE = os.environ.get(
    "MAGENT_RUNTIME_VERIFY_SKIP_UNAVAILABLE", "1"
).lower() in ("1", "true", "yes")
# Write/refesh .local-agent/runtime-verify.yaml from index.html (preview, sliders, generate).
RUNTIME_VERIFY_AUTO_BOOTSTRAP = os.environ.get(
    "MAGENT_RUNTIME_VERIFY_AUTO_BOOTSTRAP", "1"
).lower() in ("1", "true", "yes")
# Only auto-bootstrap on web-repair / form-control turns (not every CSS typo).
RUNTIME_VERIFY_AUTO_BOOTSTRAP_REPAIR_ONLY = os.environ.get(
    "MAGENT_RUNTIME_VERIFY_AUTO_BOOTSTRAP_REPAIR", "1"
).lower() in ("1", "true", "yes")
# A bug fix on a static page needs a browser check that fails on the old files and passes now.
BROWSER_PROOF_GATE_ENABLED = os.environ.get("MAGENT_BROWSER_PROOF_GATE", "1").lower() not in (
    "0",
    "false",
    "no",
)
BROWSER_PROOF_GATE_MAX_RETRIES = int(os.environ.get("MAGENT_BROWSER_PROOF_GATE_MAX_RETRIES", "2"))
# Tool steps left for reproducing and checking when the gate sends the model back.
BROWSER_PROOF_STEP_BONUS = int(os.environ.get("MAGENT_BROWSER_PROOF_STEP_BONUS", "8"))
# JSONL audit beside magent.log (tool calls, confirmations).
AUDIT_LOG_ENABLED = os.environ.get("MAGENT_AUDIT_LOG", "1").lower() not in ("0", "false", "no")
# Per-turn summary JSONL (mode, tools, gates) for debugging loops.
TURN_TRACE_ENABLED = os.environ.get("MAGENT_TURN_TRACE", "1").lower() not in ("0", "false", "no")
# Fine-grained step/tool/gate events (step-events.jsonl) + UI timeline.
STEP_TRACE_ENABLED = os.environ.get("MAGENT_STEP_TRACE", "1").lower() not in (
    "0",
    "false",
    "no",
)
# llama-server tool reliability (phase 3): 0=off 1=parse content 2=json_schema retry 3=prefer GBNF
_struct_default = "1" if LLAMA_SERVER_ENABLED else "0"
LLAMA_STRUCTURED_TOOLS = int(os.environ.get("MAGENT_LLAMA_STRUCTURED_TOOLS", _struct_default))
LLAMA_TOOL_GRAMMAR = os.environ.get("MAGENT_LLAMA_TOOL_GRAMMAR", "0").lower() in (
    "1",
    "true",
    "yes",
)
LLAMA_TOOL_JSON_SCHEMA = os.environ.get("MAGENT_LLAMA_TOOL_JSON_SCHEMA", "1").lower() not in (
    "0",
    "false",
    "no",
)
# Max extra structured completions per user turn (avoids multi-minute repair loops).
LLAMA_STRUCTURED_RETRY_MAX_PER_TURN = int(
    os.environ.get("MAGENT_LLAMA_STRUCTURED_RETRY_MAX", "1")
)
# On json_schema failure, try grammars/tool-calls.gbnf in the same repair step.
LLAMA_STRUCTURED_JSON_THEN_GRAMMAR = os.environ.get(
    "MAGENT_LLAMA_STRUCTURED_JSON_THEN_GRAMMAR", "1"
).lower() not in ("0", "false", "no")
# Smaller completion cap for structured repair only (tool JSON arrays are short).
LLAMA_STRUCTURED_REPAIR_MAX_TOKENS = int(
    os.environ.get("MAGENT_LLAMA_STRUCTURED_REPAIR_MAX_TOKENS", "3072")
)

# Strip Qwen / reasoning-model hidden reasoning blocks from visible output
THINK_TAG_NAMES = ("think", "redacted_reasoning", "reasoning")
_TH = "think"
THINK_TAG_PATTERN = rf"(?s)<{_TH}>.*?(?:</{_TH}>|$)"


class PermissionMode(str, Enum):
    READ_ONLY = "read_only"
    EDIT = "edit"
    FULL = "full"
    # FULL + no Allow/Deny prompts: workspace actions auto-allowed, risky ones auto-refused.
    AUTONOMOUS = "autonomous"


@dataclass
class AppConfig:
    workspace: Path = field(default_factory=Path.cwd)
    model_id: str | None = None
    permission: PermissionMode = PermissionMode.EDIT
    streaming: bool = True


def ensure_dirs() -> None:
    for name in ("logs", "sessions", "backups"):
        (STATE_DIR / name).mkdir(parents=True, exist_ok=True)
    AGENT_STATE_DIR.mkdir(parents=True, exist_ok=True)
