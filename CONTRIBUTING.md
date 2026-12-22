# Contributing to mAgent

Thanks for helping. mAgent is a **public preview**: bug reports, model-compatibility reports and focused
pull requests are the most useful contributions right now.

## Before you start

- **Bugs and ideas:** open an issue first (templates are provided). For larger changes, agree on the
  approach in the issue before writing code.
- **Security problems:** do **not** open a public issue — see [SECURITY.md](SECURITY.md).
- **Architecture:** read [AGENTS.md](AGENTS.md) and [docs/CLAUDE_CODE_DEVELOPER.md](docs/CLAUDE_CODE_DEVELOPER.md)
  (module map, trust gates, "where to edit"). The direction for 1.0 is in [docs/ROADMAP.md](docs/ROADMAP.md).

## Development setup (Windows)

Use a path **without spaces** (e.g. `C:\dev\magent`) and Python **3.11+**.

```powershell
git clone https://github.com/mmilde-tech/magent.git
cd magent
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
python scripts/check_test_env.py
```

`run.bat` / `magent` create the same `.venv` on first launch and install `requirements.txt` plus Playwright Chromium there; activate it before running tests. A live model is **not** needed for the test suite. To try your change end to end, set up llama-server or
LM Studio as described in [docs/QUICKSTART.md](docs/QUICKSTART.md).

## Checks (same as CI)

```powershell
python -m ruff check .
python -m pytest tests/ -q --ignore=tests/golden
```

Targeted runs while working: `python -m unittest tests.test_<area> -v`.

CI runs these on Ubuntu and Windows for every pull request. Keep them green.

## Rules for pull requests

1. **Small, focused diffs** that match the style of the file you touch.
2. **Trust gates and intent routing are safety-critical** (`magent/core/turn_end_gates.py`, `magent/core/turn_gates.py`,
   `magent/core/intent_signals.py`, `magent/security/`): every behaviour change there needs tests in `tests/`.
3. **Fixes must be general.** No code paths, fixtures or prompts written for one particular project,
   machine, path or model file.
4. **No personal data or machine paths** in code, tests or docs (use examples like `C:\projects\my-site`).
5. Do **not** commit `magent/evals/edit_repair/baselines/` scores, `.local-agent/` state, sessions, logs, model
   files or secrets.
6. Update the docs that describe what you changed (README, `docs/`, `AGENTS.md`) in the same pull request,
   and add a line under **Unreleased** in [CHANGELOG.md](CHANGELOG.md).

## Sign-off (DCO)

mAgent uses the [Developer Certificate of Origin](https://developercertificate.org/). Sign off every commit:

```powershell
git commit -s -m "Fix edit_file fuzzy match on CRLF files"
```

The `Signed-off-by:` line certifies that you wrote the change (or have the right to submit it) and that it
may be distributed under the project's [Apache-2.0 licence](LICENSE).

## Licence

By contributing you agree that your contributions are licensed under the [Apache License 2.0](LICENSE).
The [NOTICE](NOTICE) file must be kept in all copies and derived works.
