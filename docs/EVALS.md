# mAgent eval suites (P1)

Curated pytest groups for **before/after** regression when changing turn modes, gates, or tools.

```powershell
python scripts/run_evals.py --list
python scripts/run_evals.py              # p0 stability (context, write guard, git, repair)
python scripts/run_evals.py --suite gates -q
python scripts/run_evals.py --suite full -q
python scripts/run_evals.py --suite intent -q
```

Suites are defined in `evals/registry.py`. **Intent fixtures** live in `evals/fixtures/intent/*.json` (prompt → expected `TurnModeReport`); loaded by `evals/intent_eval.py`.

**Success bar (target):** ≥80% scripted eval pass, no “file destroyed”, same task stable 2/3 runs.

```powershell
python scripts/run_evals.py --intent-report   # 20 JSON intent fixtures
```

See also [STABILIZATION.md](STABILIZATION.md) for the full P0–P5 map.