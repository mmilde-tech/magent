---
name: code-review
description: Review code or a diff for real bugs, security problems and risky changes — findings first, no edits unless asked.
triggers: review my code, review the code, review this code, code review, review the changes, review my changes, review the diff, review the pr, review this pr, audit the code, security review
needs: code
version: 1.0.0
---

# code-review

Read-only unless the user asks for fixes.

1. Scope: `git_diff` (or `git_status` + the files named). Read enough surrounding code to understand each
   change — callers (`find_references`), tests, config.
2. Look for, in this order:
   - **Correctness:** wrong logic, off-by-one, unhandled `None`/empty/error paths, races, broken callers of a
     changed signature, missing awaits.
   - **Security:** injection (SQL, shell, HTML), secrets in code, path traversal, missing auth checks,
     unsafe deserialisation.
   - **Data loss / irreversible actions**, performance traps (queries in loops), missing tests for new logic.
   - Style only when it hides a bug or breaks the project's own conventions.
3. Verify each finding: point to the exact line and describe the input that breaks it. Drop anything you
   cannot back up — a short list of real problems beats a long list of guesses.

## Report
Findings sorted by severity: `file:line` — problem — concrete failing case — suggested fix (one line).
End with what you did not check (e.g. "did not run the tests").
