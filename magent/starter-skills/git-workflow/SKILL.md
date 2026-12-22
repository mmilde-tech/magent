---
name: git-workflow
description: Everyday git safely — commits with good messages, branches, merge conflicts, undoing mistakes — without losing work.
triggers: git commit, commit the, commit my, commit these, make a commit, merge conflict, resolve conflict, rebase, cherry-pick, git branch, new branch, undo the commit, revert the commit, stash
version: 1.0.0
---

# git-workflow

## Always first
`git_status` (and `git_diff`) to see what is staged, unstaged and untracked. Never assume a clean tree.

## Commits
- Stage only the files that belong to the change (`git add <paths>`, not `git add -A` blindly). Never commit
  `.env`, keys, `node_modules`, build output, `.local-agent/` — check `.gitignore`.
- Message: imperative summary ≤ 72 chars ("Fix crash when cart is empty"), blank line, why if not obvious.
  Follow the repo's style (`git log --oneline -10`).

## Branches and conflicts
- New work: `git switch -c <short-name>` from the branch the user names.
- Conflicts: open each file, keep both sides' intent, remove every `<<<<<<<`/`=======`/`>>>>>>>`, run the
  tests, then `git add` + continue (`git merge --continue` / `git rebase --continue`). Ask when the two
  sides contradict each other.

## Undo without losing work
- Uncommitted file back to last commit: `git restore <file>` — only for files the user means; it destroys
  those edits.
- Last commit not pushed: `git reset --soft HEAD~1` (keeps changes). Pushed: `git revert <sha>`.
- Before anything risky: `git stash push -m "before <action>"` or a backup branch.

## Ask first, every time
`git push` (any), force push, `reset --hard`, `clean -fd`, deleting branches, rewriting history that was
pushed. mAgent's autonomous mode refuses push and discard-all on its own.
