# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""``magent doctor`` — one screen that says whether this install can work, and what to fix.

No network calls except to the local model server. ``--json`` output is what bug reports ask for; it holds
no secrets (no env values except the MAGENT_* settings mAgent itself reads, with key-like names removed).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

OK, WARN, FAIL = "ok", "warn", "fail"


def _health(host: str) -> str:
    try:
        with urllib.request.urlopen(f"{host.rstrip('/')}/health", timeout=2) as resp:
            return "ready" if resp.status == 200 else f"HTTP {resp.status}"
    except urllib.error.HTTPError as exc:
        return "loading" if exc.code == 503 else f"HTTP {exc.code}"
    except Exception:
        return "not running"


def collect() -> dict[str, Any]:
    from magent import config, paths
    from magent.__about__ import __version__
    from magent.platform import os_description
    from magent.platform.hardware import probe

    hw = probe()
    checks: list[dict[str, str]] = []

    def check(name: str, status: str, detail: str, fix: str = "") -> None:
        checks.append({"name": name, "status": status, "detail": detail, "fix": fix})

    py_ok = sys.version_info >= (3, 11)
    check("Python", OK if py_ok else FAIL, sys.version.split()[0], "" if py_ok else "Install Python 3.11+")

    cfg = paths.user_config_file()
    uc = config.USER_CONFIG
    if uc.error:
        check("config.toml", FAIL, uc.error, "Fix the file or run `magent setup` again")
    elif uc.loaded:
        check("config.toml", OK, str(cfg))
    else:
        check("config.toml", WARN, f"not found ({cfg})", "Run `magent setup`")

    from magent import providers
    from magent.providers.registry import ProviderError, check_usable

    try:
        prov = providers.active_provider()
        problem = check_usable(prov)
        check(
            "Provider",
            FAIL if problem else OK,
            f"{prov.name} ({prov.kind}, {prov.label})" + (f" model={prov.model}" if prov.model else ""),
            problem or "",
        )
    except ProviderError as exc:
        prov = None
        check("Provider", FAIL, str(exc), "Fix config.toml or MAGENT_PROVIDER")
    from magent.security import internet
    from magent.tools.web_search import search_backend

    check(
        "Internet",
        OK,
        f"{internet.mode()} ({internet.source()}); web search: {search_backend()}",
        "" if internet.mode() != "off" else "Private mode. `magent internet ask` allows online actions with approval",
    )
    for name, other in providers.configured_providers().items():
        if prov is not None and name == prov.name:
            continue
        check(f"Provider {name}", OK, f"{other.kind}, {other.label} (not active)")
    if prov is not None and not prov.implicit:
        state = _health(prov.base_url.removesuffix("/v1")) if prov.is_local and prov.base_url else "not checked"
        check("Server status", OK if state in ("ready", "not checked") else WARN, f"{prov.base_url}: {state}")
        return _finish(checks, hw, cfg)

    exe = Path(config.LLAMA_SERVER_EXE) if config.LLAMA_SERVER_EXE else None
    model = Path(config.LLAMA_MODEL_PATH) if config.LLAMA_MODEL_PATH else None
    if config.LLAMA_SERVER_ENABLED:
        check(
            "llama-server",
            OK if exe and exe.is_file() else FAIL,
            str(exe),
            "" if exe and exe.is_file() else "File missing — run `magent setup`",
        )
        size = f"{model.stat().st_size / 1073741824:.1f} GB" if model and model.is_file() else "missing"
        check(
            "Model",
            OK if model and model.is_file() else FAIL,
            f"{model} ({size})",
            "" if model and model.is_file() else "Run `magent setup` to download a model",
        )
        check("llama-server args", OK, config.LLAMA_SERVER_ARGS)
    else:
        check(
            "Model server",
            WARN,
            f"no llama-server configured; using LM Studio at {config.LM_STUDIO_HOST}",
            "Run `magent setup` (or start LM Studio and load a model)",
        )
    state = _health(config.LM_STUDIO_HOST)
    check(
        "Server status",
        OK if state == "ready" else WARN,
        f"{config.LM_STUDIO_HOST}: {state}",
        "" if state == "ready" else "Starts automatically with `magent`" if config.LLAMA_SERVER_ENABLED else "",
    )

    return _finish(checks, hw, cfg)


def _tier_check() -> tuple[str, str] | None:
    """(detail, how-to) for the model tier and the budgets it gives, each with its source."""
    from magent import config
    from magent.core import capabilities

    model_id = ""
    try:
        from magent import providers

        prov = providers.active_provider()
        if not prov.implicit:
            model_id = prov.model
    except Exception:
        pass
    if not model_id and config.LLAMA_SERVER_ENABLED:
        from magent.core.llama_server import coder_model_path

        model_id = coder_model_path().stem
    if not model_id:
        return None
    try:
        caps = capabilities.current_capabilities(model_id, cloud_lookup=False)
        knobs = capabilities.planned_knobs(caps)
    except Exception as exc:
        return f"unknown ({exc})", ""
    shown = ", ".join(
        f"{k.lower()}={'off' if v in (0, False) else 'on' if v is True else v}"
        + ("" if src.startswith("tier ") else f" [{src}]")
        for k, (v, src) in sorted(knobs.items())
    )
    return f"{caps.summary()}; {shown}", "MAGENT_MODEL_TIER=compact|standard|large|frontier pins a tier"


def _finish(checks: list[dict[str, str]], hw: Any, cfg: Path) -> dict[str, Any]:
    from magent import config, paths
    from magent.__about__ import __version__
    from magent.platform import os_description

    def check(name: str, status: str, detail: str, fix: str = "") -> None:
        checks.append({"name": name, "status": status, "detail": detail, "fix": fix})

    try:
        import playwright  # noqa: F401

        check("Browser checks (Playwright)", OK, "installed")
    except ImportError:
        check(
            "Browser checks (Playwright)",
            WARN,
            "not installed (web pages are checked without a browser)",
            f'"{sys.executable}" -m pip install playwright && "{sys.executable}" -m playwright install chromium',
        )
    tier = _tier_check()
    if tier is not None:
        check("Model tier", OK, *tier)
    node = shutil.which("node")
    check("Node.js", OK if node else WARN, node or "not found (JS/TS syntax checks are skipped)")
    git = shutil.which("git")
    check("git", OK if git else WARN, git or "not found (git tools disabled)")

    return {
        "magent": __version__,
        "python": sys.version.split()[0],
        "os": os_description(),
        "hardware": hw.summary(),
        "state_dir": str(config.AGENT_STATE_DIR),
        "data_dir": str(paths.user_data_dir()),
        "config_file": str(cfg),
        "checks": checks,
    }


def run(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="magent doctor", description="Check this mAgent install.")
    p.add_argument("--json", action="store_true", help="machine-readable output (for bug reports)")
    args = p.parse_args(argv)
    report = collect()
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"mAgent {report['magent']} | Python {report['python']} | {report['os']}")
        print(f"Hardware: {report['hardware']}")
        print(f"State: {report['state_dir']}")
        print()
        marks = {OK: "OK  ", WARN: "WARN", FAIL: "FAIL"}
        for c in report["checks"]:
            print(f"  [{marks[c['status']]}] {c['name']}: {c['detail']}")
            if c["fix"]:
                print(f"         -> {c['fix']}")
    return 1 if any(c["status"] == FAIL for c in report["checks"]) else 0
