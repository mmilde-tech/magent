# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from magent.config import PermissionMode
from magent.security.permissions import can_run_shell
from magent.core.shell_runtime import shell_name
from magent.tools.terminal import shell_command_blocked, tool_run_terminal

VERIFY_FILE = ".local-agent/verify.yaml"
DEFAULT_TIMEOUT = 180


@dataclass
class VerifyHook:
    command: str
    match: str | None = None
    name: str | None = None
    timeout_sec: int = DEFAULT_TIMEOUT


@dataclass
class VerifyGateReport:
    config_path: str | None
    title: str | None = None
    hooks_run: list[str] = field(default_factory=list)
    failures: list[dict] = field(default_factory=list)
    skipped: list[dict] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    passed: bool = True

    def activity_lines(self) -> list[str]:
        if not self.config_path and not self.title:
            if not self.hooks_run and not self.failures and not self.skipped:
                return []
        head = self.title or (VERIFY_FILE if self.config_path else "verify")
        lines = [f"Verify gate — {head}"]
        for label in self.hooks_run:
            lines.append(f"OK  {label}")
        for item in self.failures:
            lines.append(f"FAIL {item.get('name', item.get('command', '?'))}: {str(item.get('error', ''))[:100]}")
        for item in self.skipped:
            name = str(item.get("name", "?"))
            reason = str(item.get("reason", ""))[:200]
            if name.startswith("contrast ("):
                lines.append(f"NOTE {name}: {reason}")
            else:
                lines.append(f"SKIP {item.get('name', '?')}: {reason[:80]}")
        for rel in self.artifacts:
            lines.append(f"SHOT {rel}")
        if self.passed and not self.failures:
            if self.title:
                lines.append(f"Verify: {self.title} passed")
            elif self.skipped and not self.hooks_run:
                lines.append(
                    "Verify: verify.yaml skipped (Deny or EDIT — use Allow on prompt or /permissions full)"
                )
            elif self.hooks_run:
                lines.append("Verify: all project hooks passed")
            else:
                lines.append("Verify: no hooks matched this edit")
        return lines


def verify_config_path(workspace: Path) -> Path:
    return workspace.resolve() / ".local-agent" / "verify.yaml"


def load_verify_hooks(workspace: Path) -> tuple[list[VerifyHook], str | None]:
    path = verify_config_path(workspace)
    if not path.is_file():
        return [], None
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return [], str(e)
    try:
        import yaml  # type: ignore[import-untyped]
    except ImportError:
        return [], "PyYAML not installed — pip install pyyaml to use verify.yaml"
    try:
        data = yaml.safe_load(raw)
    except Exception as e:
        return [], f"Invalid verify.yaml: {e}"
    if not data or not isinstance(data, dict):
        return [], "verify.yaml must be a YAML mapping (version + after_edit list)."
    entries = data.get("after_edit")
    if entries is None:
        return [], None
    if not isinstance(entries, list):
        return [], "after_edit must be a list"
    hooks: list[VerifyHook] = []
    for i, item in enumerate(entries):
        if not isinstance(item, dict):
            return [], f"after_edit[{i}] must be a mapping"
        cmd = item.get("command")
        if not cmd or not isinstance(cmd, str):
            return [], f"after_edit[{i}] needs command: string"
        hooks.append(
            VerifyHook(
                command=cmd.strip(),
                match=str(item["match"]).strip() if item.get("match") else None,
                name=str(item["name"]).strip() if item.get("name") else (cmd.strip()[:40]),
                timeout_sec=int(item.get("timeout_sec", DEFAULT_TIMEOUT)),
            )
        )
    return hooks, None


def _rel_match(pattern: str, rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").lstrip("./")
    pat = pattern.replace("\\", "/")
    if fnmatch.fnmatch(norm, pat):
        return True
    if "**" in pat and fnmatch.fnmatch(norm, pat.replace("**", "*")):
        return True
    return PurePosixPath(norm).match(pat)


def hooks_for_edit(hooks: list[VerifyHook], touched: list[str]) -> list[VerifyHook]:
    if not touched:
        return []
    selected: list[VerifyHook] = []
    for hook in hooks:
        if not hook.match:
            selected.append(hook)
            continue
        if any(_rel_match(hook.match, p) for p in touched):
            selected.append(hook)
    return selected


def evaluate_verify_gate(
    workspace: Path,
    touched_paths: set[str] | list[str],
    *,
    permission: PermissionMode,
    skip_without_full: bool,
) -> VerifyGateReport:
    touched = [p.replace("\\", "/") for p in touched_paths]
    hooks, err = load_verify_hooks(workspace)
    cfg = str(verify_config_path(workspace)) if verify_config_path(workspace).is_file() else None
    if err:
        return VerifyGateReport(
            config_path=cfg,
            passed=False,
            failures=[{"name": "verify.yaml", "error": err}],
        )
    if not hooks:
        return VerifyGateReport(config_path=cfg, passed=True)
    to_run = hooks_for_edit(hooks, touched)
    if not to_run:
        return VerifyGateReport(config_path=cfg, passed=True)
    if not can_run_shell(permission):
        if skip_without_full:
            return VerifyGateReport(
                config_path=cfg,
                passed=True,
                skipped=[
                    {
                        "name": "all hooks",
                        "reason": (
                            "FULL ACCESS required — click Allow on the verify prompt, or /permissions full"
                        ),
                    }
                ],
            )
        return VerifyGateReport(
            config_path=cfg,
            passed=False,
            failures=[
                {
                    "name": "verify.yaml",
                    "error": "Project verify.yaml exists but permission is not FULL — set /permissions to full.",
                }
            ],
        )
    report = VerifyGateReport(config_path=cfg)
    from magent.security import internet
    from magent.security.network_policy import classify_command

    offline = internet.mode() == "off"
    for hook in to_run:
        label = hook.name or hook.command[:48]
        if offline and classify_command(hook.command) is not None:
            internet.log_event("network_shell", hook.command, "blocked")
            report.skipped.append({"name": label, "reason": "uses the network; internet is off (private mode)"})
            continue
        block = shell_command_blocked(hook.command)
        if block:
            report.failures.append(
                {
                    "name": label,
                    "command": hook.command,
                    "error": block,
                }
            )
            continue
        result = tool_run_terminal(
            workspace,
            hook.command,
            permission,
            timeout_sec=hook.timeout_sec,
        )
        if result.get("success"):
            report.hooks_run.append(label)
            continue
        err_text = result.get("error") or result.get("stderr") or f"exit {result.get('exit_code')}"
        report.failures.append(
            {
                "name": label,
                "command": hook.command,
                "error": str(err_text)[:2000],
                "stdout": (result.get("stdout") or "")[:500],
                "stderr": (result.get("stderr") or "")[:500],
                "exit_code": result.get("exit_code"),
            }
        )
    report.passed = not report.failures
    return report


def format_verify_full_access_prompt(
    workspace: Path, touched_paths: set[str] | list[str]
) -> str | None:
    """Human-readable prompt when verify.yaml hooks need FULL for this edit."""
    cfg = verify_config_path(workspace)
    if not cfg.is_file():
        return None
    hooks, err = load_verify_hooks(workspace)
    if err or not hooks:
        return None
    to_run = hooks_for_edit(hooks, [p.replace("\\", "/") for p in touched_paths])
    if not to_run:
        return None
    lines = [
        "PROJECT VERIFY (verify.yaml)",
        "────────────────────────────",
        f"These hooks run {shell_name()} in your workspace and need FULL ACCESS.",
        "Allow = run hooks now (permission restored to previous after). Deny = skip hooks.",
        "",
        f"Config: {cfg}",
        "Hooks for this edit:",
    ]
    for hook in to_run:
        name = hook.name or "(unnamed)"
        cmd = hook.command.replace("\n", " ").strip()
        if len(cmd) > 220:
            cmd = cmd[:217] + "…"
        lines.append(f"  • {name}")
        lines.append(f"    $ {cmd}")
    lines.append("")
    lines.append("Only Allow if you trust this project and these commands.")
    return "\n".join(lines)


def verify_gate_nudge_message(report: VerifyGateReport) -> str:
    parts = [
        "Project verification blocked finishing this turn (verify.yaml). Fix failures or adjust hooks.",
        "",
    ]
    for item in report.failures:
        parts.append(f"• {item.get('name', 'hook')}")
        parts.append(f"  command: {item.get('command', '?')}")
        parts.append(f"  error: {item.get('error', '?')[:800]}")
        if item.get("stderr"):
            parts.append(f"  stderr: {item['stderr'][:400]}")
        parts.append("")
    parts.append("Re-run after fixes. Check .local-agent/verify.yaml or use /verify to inspect.")
    return "\n".join(parts)


def doctor_verify_lines(workspace: Path) -> list[str]:
    path = verify_config_path(workspace)
    if not path.is_file():
        return ["verify.yaml: not configured (optional)"]
    hooks, err = load_verify_hooks(workspace)
    if err:
        return [f"verify.yaml: INVALID — {err}"]
    return [f"verify.yaml: OK — {len(hooks)} hook(s) in after_edit"]
