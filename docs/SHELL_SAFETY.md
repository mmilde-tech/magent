# Shell safety (FULL permission)

mAgent is **not a sandbox**. When permission is **FULL**, `run_terminal` runs commands in your workspace with the host shell (**PowerShell** on Windows; **PowerShell 7** if `pwsh` is on PATH).

**Allow vs failed command:** A red `run_terminal` after you clicked **Allow** usually means the command ran and returned a non-zero exit code (syntax error, missing tool), not that the dialog blocked execution. Check the activity line for `Shell ran (Allow) but failed` and the tool `hint` field.

On Windows without PowerShell 7, mAgent rewrites `&&` to `;` for common model mistakes. Prefer `search_in_files` over `grep`.

## Guard rails

- Regex blocklist in `magent/tools/terminal.py` (destructive OS commands).
- **Exfil guard** (`magent/security/shell_exfil.py`): blocks obvious “upload `.env` / keys via curl/wget” combos; extra **EXFIL RISK** Allow prompt when a command mixes network clients with secrets or upload flags. Those commands **never** join the session allowlist (`Allow once` does not apply). Off with `MAGENT_SHELL_EXFIL_GUARD=0`.
- Extra checks in `magent/security/confirm.py` for installs, `rm -rf`, `sudo`, `find -delete`, etc.
- With `SHELL_CONFIRM_EVERY` (default **on** in `magent/config.py`), each new shell command prompts **Allow/Deny** in FULL mode. Allowing once adds that **exact** command string to a session allowlist so repeats skip the dialog.

Set `MAGENT_SHELL_CONFIRM_EVERY=0` in the environment to disable per-command confirm (risky installs still prompt).

## Reading outside the workspace

The read, list, and search tools may look at a folder or file outside the workspace after you allow it:

- The prompt shows the full path. Allowing a folder covers everything in it; allowing a file covers only that file.
- The approval lasts until you quit mAgent. It is not saved.
- Writing, editing, copying, moving, and deleting outside the workspace stay blocked by the file tools.
- `.env` files and the MCP sign-in tokens are refused there too. Other files in an approved folder can be read, so allow only what the task needs.

This applies to the file tools. A shell command in FULL mode can reach any path your account can, so read the command before you allow it.

## Windows notes

- **`run_terminal` cwd** is already the workspace root; leading `cd` is usually unnecessary.
- **`grep` / `sed` / `awk`** may be missing — the model should use **`search_in_files`** or `Select-String`.
- Activity log distinguishes **Shell not executed** (denied) vs **Shell ran (Allow) but failed** (exit code).

## Limits

Models can obfuscate commands (`python -c`, aliases, scripts). Treat FULL mode like running commands yourself.

## Background processes

`run_terminal` with `background=true` starts a dev server or watcher and returns its local URL. The same FULL permission, Allow/Deny prompt, block list and AUTONOMOUS rules apply.

- It is stopped when the request ends, unless it was started with `keep_running=true`. Every process is stopped when mAgent closes.
- At most 4 run at once. `/processes` lists them; `/processes stop [id]` stops them.
- `verify_runtime` opens only URLs of processes mAgent started itself, never other sites or servers.
