# mAgent eval suites (P1)

Curated pytest groups for **before/after** regression when changing turn modes, gates, or tools.

```powershell
python scripts/run_evals.py --list
python scripts/run_evals.py              # p0 stability (context, write guard, git, repair)
python scripts/run_evals.py --suite gates -q
python scripts/run_evals.py --suite full -q
```

Suites are defined in `evals/registry.py`. Later: JSON fixtures with user prompt + expected gate outcomes (per MAGENT review P4).

**Success bar (target):** ≥80% scripted eval pass, no “file destroyed”, same task stable 2/3 runs.