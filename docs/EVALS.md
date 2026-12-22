# mAgent eval suites (P1)

Curated pytest groups for **before/after** regression when changing turn modes, gates, or tools.

```powershell
python scripts/run_evals.py --list
python scripts/run_evals.py              # p0 stability (context, write guard, git, repair)
python scripts/run_evals.py --suite gates -q
python scripts/run_evals.py --suite full -q
python scripts/run_evals.py --suite intent -q
```

Suites are defined in `magent/evals/registry.py`. **Intent fixtures** live in `magent/evals/fixtures/intent/*.json` (prompt → expected `TurnModeReport`); loaded by `magent/evals/intent_eval.py`.

**Success bar (target):** ≥80% scripted eval pass, no “file destroyed”, same task stable 2/3 runs.

```powershell
python scripts/run_evals.py --intent-report   # 20 JSON intent fixtures
```

### Edit-repair / project checks (any workspace)

From chat or at the shell (workspace = your project folder):

| What you want | Plain language (ACT + edit permission) | Slash / tool |
|---------------|----------------------------------------|--------------|
| Syntax on files you edited + optional local fixtures | “Verify my edits” | `/edit-evals` or `run_edit_evals` mode=plumbing |
| Syntax (+ pytest if `tests/`) | “Run project checks” | `/edit-evals workspace` |
| Pytest | “Run edit repair eval suite” | `/edit-evals suite` |
| Agent-on-fixture score | “Run live edit evals” (model server up) | `/edit-evals live` |

After any code edit, mAgent can auto-run checks at end of turn (`MAGENT_EDIT_EVALS_AUTO_PLUMBING=1`, default on). Optional per-project fixtures: [edit_repair_fixtures.md](examples/edit_repair_fixtures.md).

```powershell
python scripts/run_edit_evals.py --plumbing-only
python scripts/run_edit_evals.py --live --runs 3 --write-baseline
```

See [magent/evals/edit_repair/README.md](../evals/edit_repair/README.md).

See also [STABILIZATION.md](dev/STABILIZATION.md) for the full P0–P5 map.