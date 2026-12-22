## What and why

<!-- What does this change, and which issue does it fix? -->

## How it was tested

<!-- Tests added/updated, and any manual check with a live model (model + hardware). -->

## Checklist

- [ ] `python -m ruff check .` and `python -m pytest tests/ -q --ignore=tests/golden` pass
- [ ] Trust-gate / intent / security changes have tests in `tests/`
- [ ] The fix is general (no project-, machine- or model-file-specific code or paths)
- [ ] Docs and `CHANGELOG.md` (**Unreleased**) updated
- [ ] Commits are signed off (`git commit -s`)
