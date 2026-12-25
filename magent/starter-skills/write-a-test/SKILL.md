---
name: write-a-test
description: Add a small test that fails without the change, also in projects that have no tests yet.
version: 1.0.0
triggers: write a test, write test, add a test, add test, unit test, test for, tests for, test coverage, regression test
---

# write-a-test

1. **Use what is there.** Look for `tests/`, `test_*.py`, `*.test.js`, and the test script in `package.json`. Copy the style of one existing test.
2. **No tests yet?** Use the runner that needs no install:
   - Python: `tests/test_<name>.py` with `unittest`; run `python -m unittest discover -s tests`
   - Node: `tests/<name>.test.mjs` with `node:test` and `node:assert`; run `node --test`
   - Plain browser scripts (no exports): test in the page with `verify_runtime` and `assert_evaluate`. Do not change the app only to make it importable.
3. **Test behaviour, not code.** Call the function like its user does and compare the result. One idea per test, and a name that says it: `test_resize_keeps_left_edge`.
4. **Pick cases that can break:** the reported bug, empty input, zero or one item, the largest value.
5. **Prove the test works.** For a bug fix it must fail on the old code. If it passes before the fix, it tests the wrong thing.
6. Run the whole suite once at the end.

Do not test private helpers, library code or exact log text. Never weaken an assertion to make a test pass. Say what is wrong instead.
