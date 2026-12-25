---
name: debug-a-bug
description: Find the cause of a bug and prove the fix, instead of guessing.
version: 1.0.0
triggers: bug, not work, doesn't, does not, isn't, stops working, no longer, missing, jumps, broken, wrong, fails, failing, error, crash, loses, lost, stuck, freez, flicker, disappear, fix the, fix this, fix it, fix a
needs: code
---

# debug-a-bug

1. **Say what should happen and what happens** in one line each, from the user's words.
2. **Find the code path.** Start at the name in the repo_map or search for the visible text, id or event. Read only the functions on that path (`read_file` with `symbol`).
3. **See it fail before you edit.** Use the cheapest check that shows the bug:
   - web page: `verify_runtime` with the user's steps, `evaluate` to read the real value, and `assert_evaluate` for what the user expects (it must fail now)
   - other code: `run_tests` / `run_check`, or one short command if shell is allowed
4. **Name the cause** in one sentence: which line, and why it gives the wrong result. If you cannot, read one value more. Do not edit yet.
5. **Fix the cause, not the symptom.** Smallest change. Look for the same mistake in the callers and in similar functions.
6. **Run the same check again.** It must now pass. mAgent also runs it on the old files: a check that passes there proves nothing. Also check one neighbouring feature that uses the changed function.

If two fixes did not help, your idea of the cause is wrong. Undo the thinking, not the files: read the values at the start, middle and end of the path and see where they first go wrong.

Final reply: cause, change, and the check that passed.
