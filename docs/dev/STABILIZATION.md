# mAgent stabilization program (P0–P5)

Index of the **Senior Review** batches on `main`. Each tier is separate commits for bisect-friendly history.

| Tier | Theme | Highlights |
|------|--------|------------|
| **P0** | Confirmed bugs | Context trim pin, orphan tools, git `-z`, write guards, stale JSON, read cap, config at runtime, tool tracebacks |
| **P1** | Predictability | Eval suites, `setup_turn`, intent JSON fixtures, `TurnModeReport` data |
| **P2** | Senior-coder tools | Regex `search_in_files`, `replace_lines`, `run_tests`, stale-read digest guard |
| **P3** | Observability | `turn-trace.jsonl` per turn (`MAGENT_TURN_TRACE=0` to disable) |
| **P4** | Eval suite | 20+ intent fixtures, `run_evals.py --intent-report` |
| **P5** | Hygiene | Ruff config, doc index, eval registry `tools` suite |

**Run evals**

```powershell
python scripts/run_evals.py --suite full -q
python scripts/run_evals.py --intent-report
```

**Traces:** `%STATE_DIR%/logs/turn-trace.jsonl` (alongside `magent-audit.jsonl`). **Step events:** `step-events.jsonl` (tool/gate/loop timeline; disable with `MAGENT_STEP_TRACE=0`). **Skills:** bundled `starter-skills/` → workspace `.local-agent/skills/` + global `STATE_DIR/skills/` on startup.

**Local repo hygiene:** Runtime data defaults to `magent/.local-agent/` (`config.STATE_DIR`), not the repo root. To wipe stray root `backups/`, `sessions/`, `logs/`, and pytest caches after older runs:

```powershell
powershell -File scripts/clean_dev_state.ps1
```

---

## Post-P5 reliability (Nov 2026)

User-facing fixes and ops — separate from the P0–P5 table above.

| Area | What changed | Where to read more |
|------|----------------|-------------------|
| **State dir default** | `sessions/`, `backups/`, `logs/`, llama logs default to **`magent/.local-agent/`**, not repo root | This file · `config.STATE_DIR` · `MAGENT_STATE_DIR` |
| **Dev cleanup** | `scripts/clean_dev_state.ps1` removes legacy root `backups/`, `sessions/`, `logs/`, caches | Run after upgrading from older builds |
| **Windows shell** | PowerShell host; rewrite bash `&&` on PS 5; tool `hint` when **Allow** ran but exit ≠ 0 | [SHELL_SAFETY.md](../SHELL_SAFETY.md) |
| **llama mid-session** | **`/server`**, **`/server restart`**, one-shot auto-recover on coder connection errors | [LLAMA_SERVER.md](../LLAMA_SERVER.md) |
| **Web syntax gate** | Duplicate `<script src>` checks compare **URLs**, not tag prefix (CDN + local JS OK) | [TRUST_AND_VERIFICATION.md](../TRUST_AND_VERIFICATION.md) |
| **CI / tests** | `tests/test_shell_runtime.py`, llama `recover_all_running`, web coherence tests | `.github/workflows/test.yml` |
| **Runtime verify gate** | `verify_runtime`, `runtime-verify.yaml`, turn gate in `core/turn_gates.py` | [RUNTIME_VERIFY.md](../RUNTIME_VERIFY.md) |
| **Web smoke contrast** | Gradient darkest-stop heuristic; skip unmeasurable backgrounds as NOTE | [PLAYWRIGHT_VERIFY.md](../PLAYWRIGHT_VERIFY.md) · `tests/test_web_smoke_contrast.py` |
| **Streaming UX** | `/verbose`, `MAGENT_STREAM_VERBOSE`, live preview char limits in `config.py` | [QUICKSTART.md](../QUICKSTART.md) |

**Slash commands added/ clarified:** `/server` · `/verbose` · help footers in Textual/classic UI · connection error text mentions `/server` (not “only `/clear`”).

## Edit stability (existing projects)

| Item | Change |
|------|--------|
| **restore_file / list_file_backups** | Agent tools wrap mAgent backups — revert one path without guessing full rewrites |
| **extend-existing-app skill** | Bundled procedure for feature adds on working apps |
| **Turn suffixes** | Revert + extend intents inject `[mAgent revert]` / `[mAgent extend existing]` guidance |
| **WEB rules** | System prompt: read-before-extend, restore before rewrite |
| **Edit line budget** | `MAGENT_MAX_EDIT_LINES_PER_FILE_PER_TURN` (default **120**, `0` = off) — cumulative +/- lines per file per turn; new files exempt |

User: `/undo` (whole last turn) · `/rollback path` · `/history`

## Round 2 (cross-platform + tools)

| Item | Change |
|------|--------|
| **R2-1** | `&&` → `;` only **outside** quoted strings on PowerShell 5 |
| **R2-2** | `run_tests` allowed in **EDIT** (not only FULL) |
| **R2-3** | `replace_lines` rejects `end_line < start_line` |
| **R2-4** | (unchanged) write_file guard — use evals/tests when tuning |
| **POSIX images** | Quoted `/…` and `~/…` paths in user messages (`core/image_ref_paths.py`) |