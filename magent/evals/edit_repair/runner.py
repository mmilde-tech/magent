# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Shared edit-repair eval helpers (plumbing + optional live agent)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from magent.evals.edit_repair.mid.materialize import is_mid_fixture, materialize  # noqa: E402

FIXTURES_ROOT = Path(__file__).resolve().parent / "fixtures"
BASELINES_DIR = Path(__file__).resolve().parent / "baselines"
LIVE_CHECKPOINT_PATH = BASELINES_DIR / "live_run_checkpoint.json"


def use_mid_baselines() -> None:
    """Keep mid-size scores apart from the small fixtures' scores."""
    global BASELINES_DIR, LIVE_CHECKPOINT_PATH
    BASELINES_DIR = BASELINES_DIR / "mid"
    LIVE_CHECKPOINT_PATH = BASELINES_DIR / "live_run_checkpoint.json"
    BASELINES_DIR.mkdir(parents=True, exist_ok=True)


def live_result_from_dict(row: dict) -> LiveResult:
    return LiveResult(**{k: row[k] for k in LiveResult.__dataclass_fields__ if k in row})


def load_live_checkpoint() -> dict | None:
    if not LIVE_CHECKPOINT_PATH.is_file():
        return None
    try:
        data = json.loads(LIVE_CHECKPOINT_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def resolve_eval_model(model: str | None) -> str:
    if model and str(model).strip() and str(model).strip() != "unknown":
        return str(model).strip()
    from magent import config

    mid = getattr(config, "MODEL_ID", None) or ""
    if mid and str(mid).strip() and str(mid).strip() != "unknown":
        return str(mid).strip()
    env_model = os.environ.get("MAGENT_MODEL", "").strip()
    if env_model and env_model != "unknown":
        return env_model
    return "unknown"


def recorded_eval_model(model: str | None, rows: list[LiveResult]) -> str:
    """Prefer an explicit id, then the id stored on a live row. Never drop a known id."""
    resolved = resolve_eval_model(model)
    if resolved != "unknown":
        return resolved
    for row in rows:
        mid = (getattr(row, "model", "") or "").strip()
        if mid and mid != "unknown":
            return mid
    return "unknown"


def save_live_checkpoint(
    *,
    results: list[LiveResult],
    runs_per_fixture: int,
    model: str | None,
) -> Path:
    BASELINES_DIR.mkdir(parents=True, exist_ok=True)
    resolved = recorded_eval_model(model, results)
    payload = {
        "runs_per_fixture": runs_per_fixture,
        "model": resolved,
        "results": [r.__dict__ for r in results],
    }
    LIVE_CHECKPOINT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return LIVE_CHECKPOINT_PATH


def clear_live_checkpoint() -> None:
    try:
        LIVE_CHECKPOINT_PATH.unlink(missing_ok=True)
    except OSError:
        pass


@dataclass
class PlumbingResult:
    fixture: str
    check_passes_on_broken_fixture: bool
    must_still_pass_on_broken: bool
    check_output: str = ""
    guard_output: str = ""


@dataclass
class LiveResult:
    fixture: str
    fixed: bool
    regressed: bool
    skipped: bool
    skip_reason: str = ""
    finished: bool = False
    error: str | None = None
    iterations: int = 0
    tool_calls: int = 0
    edit_tool_errors: int = 0
    reverted_edits: int = 0
    elapsed_sec: float = 0.0
    check_output: str = ""
    guard_output: str = ""
    model: str = ""


_EVAL_ACT_CLOSURE = (
    "\n\nWhen the fix is on disk, end with one short message containing: "
    "Root cause · What changed (files) · How I verified · Not verified."
)


def _run_script(path: Path, *, workspace: Path | None = None) -> tuple[bool, str]:
    env = None
    if workspace is not None:
        import os

        env = {**os.environ, "MAGENT_EVAL_WORKSPACE": str(workspace)}
    p = subprocess.run(
        [sys.executable, str(path)],
        cwd=path.parent,
        capture_output=True,
        text=True,
        env=env,
    )
    out = (p.stdout or "") + (p.stderr or "")
    return p.returncode == 0, out.strip()


def _guard_script(fixture_dir: Path) -> Path:
    own = fixture_dir / "must_still_pass.py"
    return own if own.is_file() else fixture_dir.parent / "must_still_pass.py"


def _run_mid_plumbing(fixture_dir: Path) -> PlumbingResult:
    """Broken project must fail the check, the stored solution must pass it."""
    with tempfile.TemporaryDirectory(prefix="magent_mid_eval_") as td:
        broken = materialize(fixture_dir, Path(td) / "broken")
        solved = materialize(fixture_dir, Path(td) / "solved", solved=True)
        broken_ok, broken_out = _run_script(fixture_dir / "check.py", workspace=broken)
        solved_ok, solved_out = _run_script(fixture_dir / "check.py", workspace=solved)
        guard_ok, guard_out = _run_script(_guard_script(fixture_dir), workspace=broken)
    return PlumbingResult(
        fixture=fixture_dir.name,
        check_passes_on_broken_fixture=not broken_ok and solved_ok,
        must_still_pass_on_broken=guard_ok,
        check_output=broken_out if solved_ok else f"solution fails: {solved_out}",
        guard_output=guard_out,
    )


def run_plumbing(fixture_dir: Path) -> PlumbingResult:
    if is_mid_fixture(fixture_dir):
        return _run_mid_plumbing(fixture_dir)
    check = fixture_dir / "check.py"
    guard = fixture_dir / "must_still_pass.py"
    ok_check, out_check = _run_script(check, workspace=fixture_dir / "project")
    ok_guard, out_guard = _run_script(guard, workspace=fixture_dir / "project")
    from magent.core.tool_schema_compact import sanitize_eval_output

    ws = fixture_dir / "project"
    return PlumbingResult(
        fixture=fixture_dir.name,
        check_passes_on_broken_fixture=not ok_check,
        must_still_pass_on_broken=ok_guard,
        check_output=sanitize_eval_output(out_check, workspace=ws),
        guard_output=sanitize_eval_output(out_guard, workspace=ws),
    )


def list_fixtures(roots: list[Path] | None = None) -> list[Path]:
    """List fixture dirs under one or more roots (default: bundled mAgent fixtures)."""
    if roots is None:
        roots = [FIXTURES_ROOT]
    out: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        if not root.is_dir():
            continue
        for p in sorted(root.iterdir()):
            if not p.is_dir() or not (p / "task.txt").is_file():
                continue
            if p.name in seen:
                continue
            seen.add(p.name)
            out.append(p)
    return out


def copy_fixture_project(fixture_dir: Path, dest: Path) -> Path:
    if is_mid_fixture(fixture_dir):
        return materialize(fixture_dir, dest)
    src = fixture_dir / "project"
    if not src.is_dir():
        raise FileNotFoundError(f"No project/ under {fixture_dir}")
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest)
    return dest


def run_live_fixture(
    fixture_dir: Path,
    *,
    model: str | None = None,
    runs: int = 1,
    skip_runs: int = 0,
    progress_label: str = "",
    on_run_complete: Callable[[LiveResult], None] | None = None,
) -> list[LiveResult]:
    from magent.core import lmstudio
    from magent.core.startup import bootstrap
    from magent.core.terminal_env import configure_stdio_utf8
    from magent.evals.edit_repair.capture_ui import EvalCaptureUI

    configure_stdio_utf8()
    if not lmstudio.is_reachable():
        return [
            LiveResult(
                fixture=fixture_dir.name,
                fixed=False,
                regressed=False,
                skipped=True,
                skip_reason="LM Studio / llama-server not reachable",
            )
        ]

    task_path = fixture_dir / "task.txt"
    prompt = task_path.read_text(encoding="utf-8").strip() + _EVAL_ACT_CLOSURE
    results: list[LiveResult] = []

    prev_act_gate = os.environ.get("MAGENT_ACT_REPORT_GATE")
    os.environ["MAGENT_ACT_REPORT_GATE"] = "0"
    from magent import config as _config

    _config.ACT_REPORT_GATE_ENABLED = False
    # The developer's own MCP servers must not change scores (or be called by an eval).
    prev_mcp = (os.environ.get("MAGENT_MCP"), _config.MCP_ENABLED)
    os.environ["MAGENT_MCP"] = "0"
    _config.MCP_ENABLED = False
    # Scores compare single passes.
    prev_passes, _config.FIX_PASSES = _config.FIX_PASSES, 1

    import sys

    tag = f"{fixture_dir.name}"
    if progress_label:
        tag = f"{progress_label} {tag}"

    import time as _time

    try:
        for run_idx in range(skip_runs, runs):
            turn_started = _time.perf_counter()
            print(
                f"[edit-eval] {tag} run {run_idx + 1}/{runs} — bootstrapping session…",
                file=sys.stderr,
                flush=True,
            )
            with tempfile.TemporaryDirectory(prefix="magent_edit_eval_") as td:
                ws = Path(td)
                copy_fixture_project(fixture_dir, ws)

                model_override = model

                class Args:
                    workspace = ws
                    model = model_override
                    read_only = False
                    resume = None
                    classic = True
                    tui = False
                    no_analyze = True
                    analyze = False

                session, model_id, workspace, permission, online, err = bootstrap(
                    Args(), status_cb=lambda m: None
                )
                if err or not session:
                    results.append(
                        LiveResult(
                            fixture=fixture_dir.name,
                            fixed=False,
                            regressed=False,
                            skipped=True,
                            skip_reason=err or "bootstrap failed",
                        )
                    )
                    continue

                ui = EvalCaptureUI()
                print(
                    f"[edit-eval] {tag} run {run_idx + 1}/{runs} — agent turn (local model)…",
                    file=sys.stderr,
                    flush=True,
                )
                res = session.run_turn(prompt, ui)
                check_ok, check_out = _run_script(
                    fixture_dir / "check.py", workspace=workspace
                )
                guard_ok, guard_out = _run_script(
                    _guard_script(fixture_dir), workspace=workspace
                )

                edit_tools = {
                    "edit_file",
                    "apply_patch",
                    "replace_lines",
                    "replace_block",
                    "write_file",
                }
                edit_errors = sum(
                    1
                    for row in ui.tool_log
                    if row["name"] in edit_tools and not row["result"].get("success")
                )
                reverted = sum(
                    1 for row in ui.tool_log if row["result"].get("reverted")
                )

                elapsed = _time.perf_counter() - turn_started
                effective_model = (
                    getattr(session, "model_id", "") or model_override or model_id or ""
                ).strip()
                if not effective_model or effective_model == "unknown":
                    effective_model = resolve_eval_model(None)
                row = LiveResult(
                    fixture=fixture_dir.name,
                    fixed=check_ok,
                    regressed=not guard_ok,
                    skipped=False,
                    finished=res.finished,
                    error=res.error,
                    iterations=res.iterations,
                    tool_calls=len(ui.tool_log),
                    edit_tool_errors=edit_errors,
                    reverted_edits=reverted,
                    elapsed_sec=round(elapsed, 2),
                    check_output=check_out[:300],
                    guard_output=guard_out[:300],
                    model=effective_model,
                )
                results.append(row)
                print(
                    f"[edit-eval] {tag} run {run_idx + 1}/{runs} — "
                    f"fixed={check_ok} regress={not guard_ok} "
                    f"iters={res.iterations} tools={len(ui.tool_log)} "
                    f"reverted={reverted} edit_err={edit_errors}",
                    file=sys.stderr,
                    flush=True,
                )
                if on_run_complete:
                    on_run_complete(row)
    finally:
        if prev_act_gate is None:
            os.environ.pop("MAGENT_ACT_REPORT_GATE", None)
        else:
            os.environ["MAGENT_ACT_REPORT_GATE"] = prev_act_gate
        _config.ACT_REPORT_GATE_ENABLED = os.environ.get(
            "MAGENT_ACT_REPORT_GATE", "1"
        ).lower() not in ("0", "false", "no")
        if prev_mcp[0] is None:
            os.environ.pop("MAGENT_MCP", None)
        else:
            os.environ["MAGENT_MCP"] = prev_mcp[0]
        _config.MCP_ENABLED = prev_mcp[1]
        _config.FIX_PASSES = prev_passes
    return results


def summarize_live(rows: list[LiveResult]) -> dict:
    live = [r for r in rows if not r.skipped]
    fixed = sum(1 for r in live if r.fixed)
    regressed = sum(1 for r in live if r.regressed)
    iters = [r.iterations for r in live if r.iterations]
    times = [r.elapsed_sec for r in live if r.elapsed_sec]
    return {
        "runs": len(rows),
        "live_runs": len(live),
        "skipped": len(rows) - len(live),
        "fix_rate": round(fixed / len(live), 3) if live else None,
        "regression_rate": round(regressed / len(live), 3) if live else None,
        "regression_count": regressed,
        "mean_iterations": round(sum(iters) / len(iters), 2) if iters else None,
        "mean_elapsed_sec": round(sum(times) / len(times), 2) if times else None,
        "total_reverted_edits": sum(r.reverted_edits for r in live),
        "total_edit_errors": sum(r.edit_tool_errors for r in live),
    }


def _llm_run_metadata(model: str | None) -> dict:
    from magent import config
    from magent.core import lmstudio

    meta: dict = {
        "model": model or getattr(config, "MODEL_ID", ""),
        "llm_context_tokens": getattr(config, "LLM_CONTEXT_TOKENS", None),
        "llm_temperature_edit": getattr(config, "LLM_TEMPERATURE_EDIT", None),
    }
    try:
        meta["llama_reachable"] = lmstudio.is_reachable()
    except Exception:
        meta["llama_reachable"] = False
    return meta


def write_live_scores(
    rows: list[LiveResult],
    summary: dict,
    *,
    model: str | None = None,
    runs_per_fixture: int = 1,
) -> Path:
    BASELINES_DIR.mkdir(parents=True, exist_ok=True)
    path = BASELINES_DIR / "live_scores.json"
    resolved = recorded_eval_model(model, rows)
    payload = {
        "recorded_at": __import__("datetime").datetime.utcnow().isoformat() + "Z",
        "runs_per_fixture": runs_per_fixture,
        "llm": _llm_run_metadata(resolved),
        "summary": summary,
        "results": [r.__dict__ for r in rows],
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def write_performance_review_md(
    rows: list[LiveResult],
    summary: dict,
    *,
    model: str | None = None,
    runs_per_fixture: int = 1,
    complete: bool = False,
) -> Path:
    """Markdown snapshot for Claude Code / Cursor review of live edit-repair performance."""
    from datetime import datetime, timezone

    BASELINES_DIR.mkdir(parents=True, exist_ok=True)
    path = BASELINES_DIR / "LIVE_EVAL_REVIEW.md"
    resolved = recorded_eval_model(model, rows)
    meta = _llm_run_metadata(resolved)
    live = [r for r in rows if not r.skipped]
    fixed = sum(1 for r in live if r.fixed)
    lines = [
        "# mAgent live edit-repair eval",
        "",
        f"- **Updated:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- **Status:** {'complete' if complete else 'in progress'}",
        f"- **Model:** `{resolved}`",
        f"- **Runs per fixture:** {runs_per_fixture}",
        f"- **LLM reachable (at write):** {meta.get('llama_reachable')}",
        "",
        "## Summary",
        "",
        f"- Live runs recorded: **{len(live)}**",
        f"- Fix rate: **{summary.get('fix_rate')}**",
        f"- Regression rate: **{summary.get('regression_rate')}**",
        f"- Mean iterations: **{summary.get('mean_iterations')}**",
        f"- Mean elapsed (sec): **{summary.get('mean_elapsed_sec')}**",
        f"- Total edit tool errors: **{summary.get('total_edit_errors')}**",
        f"- Total reverted edits: **{summary.get('total_reverted_edits')}**",
        "",
        "## Per-run rows",
        "",
        "| Fixture | Model | Fixed | Regress | Iters | Tools | Edit err | Reverted | sec |",
        "|---------|-------|-------|---------|-------|-------|----------|----------|-----|",
    ]
    for r in rows:
        if r.skipped:
            lines.append(f"| {r.fixture} | — | skip | — | — | — | — | — | — |")
            continue
        lines.append(
            f"| {r.fixture} | {r.model or resolved} | {r.fixed} | {r.regressed} | "
            f"{r.iterations} | {r.tool_calls} | {r.edit_tool_errors} | "
            f"{r.reverted_edits} | {r.elapsed_sec} |"
        )
    lines.extend(
        [
            "",
            "## Artifacts",
            "",
            "- `live_scores.json` — machine-readable scores + model metadata",
            "- `latest.json` — baseline bundle when `--write-baseline` is set",
            "- `live_run_checkpoint.json` — resume checkpoint while a long run is active",
            "",
            f"_Fixed {fixed}/{len(live) or 1} non-skipped runs in this snapshot._",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write_plumbing_baseline(rows: list[PlumbingResult], *, label: str = "plumbing") -> Path:
    BASELINES_DIR.mkdir(parents=True, exist_ok=True)
    path = BASELINES_DIR / f"{label}.json"
    payload = {
        "fixtures": len(rows),
        "all_broken_checks_fail": all(r.check_passes_on_broken_fixture for r in rows),
        "all_guards_pass_on_broken": all(r.must_still_pass_on_broken for r in rows),
        "results": [r.__dict__ for r in rows],
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def write_baseline(rows: list[LiveResult], summary: dict, *, label: str = "latest") -> Path:
    BASELINES_DIR.mkdir(parents=True, exist_ok=True)
    path = BASELINES_DIR / f"{label}.json"
    payload = {
        "summary": summary,
        "results": [r.__dict__ for r in rows],
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path