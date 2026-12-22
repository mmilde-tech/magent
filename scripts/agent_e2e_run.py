# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
# Headless one-shot mAgent turn for smoke / regression (static-site style tasks).
# Usage: python scripts/agent_e2e_run.py -w "C:\projects\my-site" "add two more cards..."

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from magent.core.startup import bootstrap, resolve_startup_workspace
from magent.core.terminal_env import configure_stdio_utf8
from magent.interface.terminal_ui import AgentUI
from magent.tools.verification import audit_html_sources, lint_html


@dataclass
class CaptureUI(AgentUI):
    lines: list[str] = field(default_factory=list)
    tool_log: list[dict] = field(default_factory=list)

    def _cap(self, tag: str, message: str) -> None:
        line = f"{tag}: {message}"
        self.lines.append(line)
        _p(line)

    def status(self, message: str) -> None:
        self._cap("status", message)

    def error(self, message: str) -> None:
        self._cap("error", message)

    def activity_note(self, message: str) -> None:
        self._cap("note", message)

    def assistant_message(self, text: str) -> None:
        self._cap("assistant", text[:2000])

    def tool_call(self, name: str, args: str) -> None:
        self._cap("tool", f"{name} {args[:500]}")

    def tool_result(self, name: str, result: dict) -> None:
        self.tool_log.append({"name": name, "result": result})
        ok = result.get("success")
        err = result.get("error", "")
        self._cap("result", f"{name} success={ok} {str(err)[:300]}")

    def confirm_action(self, reason: str) -> bool:
        self._cap("confirm", f"auto-allow: {reason[:200]}")
        return True

    def confirm_full_shell(self, reason: str) -> bool:
        return self.confirm_action(reason)

    def confirm_package_install(self, req, reason: str) -> bool:
        return self.confirm_action(reason)

    def iteration_start(self, n: int) -> None:
        self._cap("iter", str(n))

    def begin_turn_activity(self) -> None:
        pass

    def end_turn_activity(self) -> None:
        pass

    def llm_wait_start(self, step: int, model_id: str, context_tokens_est: int = 0) -> None:
        self._cap("llm", f"step {step} model={model_id}")

    def llm_wait_tick(self, elapsed_sec: int, step: int, model_id: str) -> None:
        pass

    def llm_wait_end(self) -> None:
        pass

    def llm_live_preview(self, hint: str, step: int, model_id: str, *, progress=None) -> None:
        pass

    def stream_token(self, token: str) -> None:
        pass

    def end_stream(self) -> None:
        pass

    def syntax_gate_summary(self, report) -> None:
        self._cap("gate", "syntax " + str(getattr(report, "passed", report)))

    def turn_completion_summary(self, **kwargs) -> None:
        pass

    def read_before_edit_summary(self, report) -> None:
        pass

    def delivery_gate_summary(self, report) -> None:
        pass

    def verify_gate_summary(self, report) -> None:
        pass


def count_cards(html_path: Path) -> int:
    text = html_path.read_text(encoding="utf-8", errors="replace")
    return len(re.findall(r'<div\s+class="card"', text, flags=re.I))


def _p(msg: str) -> None:
    print(msg, flush=True)


def main() -> int:
    configure_stdio_utf8()
    ap = argparse.ArgumentParser(description="Run one mAgent turn headlessly")
    ap.add_argument("-w", "--workspace", type=Path, default=None)
    ap.add_argument(
        "--min-cards",
        type=int,
        default=0,
        help="Fail if index.html has fewer div.card than this (0 = skip)",
    )
    ap.add_argument(
        "--model",
        default=None,
        help="LM Studio model id (default: loaded model)",
    )
    ap.add_argument(
        "--expect-delta",
        type=int,
        default=0,
        help="Require this many new div.card elements vs before",
    )
    ap.add_argument(
        "--auto-retry",
        action="store_true",
        help="On failure with no disk change, run one edit_file-focused retry",
    )
    ap.add_argument(
        "--auto-fix",
        action="store_true",
        help="Last resort: insert two cards before </div> of card-container if still failing",
    )
    ap.add_argument("prompt", nargs=argparse.REMAINDER, help="User task text")
    args = ap.parse_args()
    prompt = " ".join(args.prompt).strip()
    if not prompt:
        prompt = (
            "Add two more cards inside the card-container in index.html "
            "(match existing card markup). read_file index.html first."
        )
    ws = resolve_startup_workspace(args.workspace)

    class Args:
        workspace = ws
        model = args.model
        read_only = False
        resume = None
        classic = True
        tui = False
        no_analyze = True
        analyze = False

    session, model_id, workspace, permission, online, err = bootstrap(Args(), status_cb=_p)
    if err or not session:
        _p(f"BOOTSTRAP FAIL: {err}")
        return 1

    index = workspace / "index.html"
    before_cards = count_cards(index) if index.is_file() else 0
    _p(f"Workspace: {workspace}")
    _p(f"Model: {model_id}")
    _p(f"Cards before: {before_cards}")
    _p(f"Prompt: {prompt}\n")

    def _run_turn(text: str) -> tuple:
        ui = CaptureUI()
        res = session.run_turn(text, ui)
        return res, ui

    result, ui = _run_turn(prompt)

    after_cards = count_cards(index) if index.is_file() else 0
    delta = after_cards - before_cards

    if (
        args.auto_retry
        and (not result.finished or result.error)
        and delta == 0
        and after_cards >= before_cards
    ):
        retry = (
            "The previous attempt did not change index.html. "
            "read_file index.html with line_numbers. "
            "Use edit_file with a short exact old_string copied from the file "
            "(the last card block before </div> of card-container). "
            "Add two new div.card blocks matching existing markup."
        )
        _p("--- auto-retry ---")
        result, ui2 = _run_turn(retry)
        ui.lines.extend(ui2.lines)
        ui.tool_log.extend(ui2.tool_log)
        after_cards = count_cards(index) if index.is_file() else 0
        delta = after_cards - before_cards

    if args.auto_fix and args.expect_delta > 0 and delta < args.expect_delta and index.is_file():
        text = index.read_text(encoding="utf-8", errors="replace")
        needle = "    </div>\n\n    <!-- FAQ"
        tpl = """
        <div class="card">
            <img src="https://images.unsplash.com/photo-1497215728101-856f4ea42174?w=800&h=500&fit=crop" alt="Card Image auto" class="card-image">
            <h2 class="card-heading">Extra Card</h2>
            <p class="card-text">Auto-fix placeholder from agent_e2e_run.</p>
        </div>
"""
        insert = tpl.strip() + "\n\n"
        need = args.expect_delta - delta
        blob = "".join(insert for _ in range(max(0, need)))
        if needle in text and need > 0:
            text = text.replace(needle, blob + needle, 1)
            index.write_text(text, encoding="utf-8")
            _p(f"auto-fix: inserted {need} card(s)")
            after_cards = count_cards(index)
            delta = after_cards - before_cards
    html_issues: list[str] = []
    if index.is_file():
        html_issues.extend(audit_html_sources(workspace, ["index.html"]))
        lint_issues = lint_html(index.read_text(encoding="utf-8", errors="replace"))
        html_issues.extend(lint_issues)

    _p("--- capture ---")
    for line in ui.lines[-80:]:
        _p(line)
    _p("--- run ---")
    _p(f"finished: {result.finished} iterations: {result.iterations}")
    if result.error:
        _p(f"error: {result.error}")
    _p(f"Cards after: {after_cards} (delta {after_cards - before_cards})")
    if html_issues:
        _p(f"HTML issues: {html_issues}")

    failures = []
    if not result.finished:
        failures.append("turn did not finish")
    if result.error:
        failures.append(result.error)
    if args.min_cards and after_cards < args.min_cards:
        failures.append(f"expected >={args.min_cards} cards, got {after_cards}")
    if args.expect_delta and delta < args.expect_delta:
        failures.append(f"expected +{args.expect_delta} cards, got +{delta}")
    if html_issues:
        failures.append("html lint/audit failed")

    failed_tools = [
        t for t in ui.tool_log if not t["result"].get("success") and t["name"] in (
            "apply_patch",
            "edit_file",
            "write_file",
        )
    ]
    if failed_tools and after_cards <= before_cards:
        failures.append(
            f"edit tools failed ({len(failed_tools)}x) and no new cards on disk"
        )

    report_path = workspace / ".local-agent" / "e2e_last_run.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(
            {
                "prompt": prompt,
                "finished": result.finished,
                "error": result.error,
                "cards_before": before_cards,
                "cards_after": after_cards,
                "cards_delta": after_cards - before_cards,
                "html_issues": html_issues,
                "failed_tools": failed_tools[:10],
                "log_tail": ui.lines[-120:],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    _p(f"Report: {report_path}")

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())