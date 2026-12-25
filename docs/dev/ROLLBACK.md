# Going back to an earlier working version

Every phase of the 1.0 plan lands on `main` through its own branch and gets a tag. Before the 1.0 work
started, both repos got a backup tag. Tags are local until you push them (`git push origin --tags`).

| Tag | Repo | What it is |
|-----|------|------------|
| `backup/pre-1.0-work` | magent, magent-desktop | `main` as it was before the Phase 1 merge (core 0.2.0, Desktop 0.3.58) |
| `backup/phase-1-wip` | magent | `phase-1-package` before it was finished |
| `v0.3.0` | magent | Phase 1 done (package restructure, user state dir) |
| `v<x.y.z>` | magent | one tag per later phase (see CHANGELOG.md) |

## Look at or run an old version (nothing is lost)

```powershell
cd E:\work\magent
git switch -c try-old backup/pre-1.0-work   # new branch at the old version
# ... run it ...
git switch main                              # back to the newest version
git branch -D try-old
```

Do the same in `magent-desktop` with the same tag name, so core and Desktop match.

## Make an old version the current `main` again

Only if a newer version is broken and cannot be fixed quickly. This keeps the newer commits in history:

```powershell
git switch main
git revert --no-edit -m 1 <merge-commit>     # undo one merged phase (see: git log --merges --oneline)
```

## State files

Since 0.3.0 mAgent keeps its own state (sessions, settings, MCP sign-ins) in a per-user folder
(`%LOCALAPPDATA%\mAgent`, `~/.local/state/magent`). The old `<install>/.local-agent/` folder was only
**copied** there, never moved, so a version from before 0.3.0 still finds its files where it left them.
