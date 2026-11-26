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

**Traces:** `%STATE_DIR%/logs/turn-trace.jsonl` (alongside `magent-audit.jsonl`).

**Local repo hygiene:** Runtime data defaults to `magent/.local-agent/` (`config.STATE_DIR`), not the repo root. To wipe stray root `backups/`, `sessions/`, `logs/`, and pytest caches after older runs:

```powershell
powershell -File scripts/clean_dev_state.ps1
```