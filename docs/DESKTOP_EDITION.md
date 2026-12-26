# mAgent Desktop (Windows app)

**mAgent Desktop** is a separate installable **Electron shell** for the same agent core as terminal mAgent. It shares sessions, settings, permissions, and llama-server setup — only the UI differs (window + Monaco file peek, command palette, context meter).

| | **Terminal mAgent** | **mAgent Desktop** |
|--|---------------------|---------------------|
| **Repo** | [mmilde-tech/magent](https://github.com/mmilde-tech/magent) | [mmilde-tech/magent-desktop](https://github.com/mmilde-tech/magent-desktop) |
| **Run** | `magent` in PowerShell / Windows Terminal | Start menu **mAgent Desktop** |
| **Install** | Python venv + `install-cli.bat` (or mAgent Kit) | `mAgent-Desktop-Setup-<version>.exe` |
| **Core code** | This repo | Loaded live via `MAGENT_CORE_PATH` — **not** duplicated in the installer |

Desktop does **not** replace or modify the `magent` CLI. You can use both; avoid opening the **same session id** in both UIs at once.

## Prerequisites (same as terminal)

1. **Python 3.11+** and a working **mAgent** clone with `.venv` (Kit or manual install).
2. **Qwen Coder** on **llama-server :8080** (mAgent Kit, `setx`, or env in `.local-agent`) — see [MAGENT_KIT.md](MAGENT_KIT.md) and [LLAMA_SERVER.md](LLAMA_SERVER.md).
3. Optional **vision** model on **:8081** for image attach — same as terminal.

The Desktop installer bundles the **bridge** (FastAPI + WebSocket) and **UI**. The **agent loop, tools, gates, and llama recovery** live in this **magent** repo and are picked up on restart when `MAGENT_CORE_PATH` points here.

Since core 0.3 the code lives in the `magent` package. The bridge still imports the old names (`core.*`, `config`);
it calls `magent._legacy_imports.install()` on start, which maps them onto the same `magent.*` modules. Older
bridges cannot load core 0.3+ — update Desktop together with core. The old names are removed in core 1.1.

## End users — install without commands

1. Build or obtain **`mAgent-Desktop-Setup-<version>.exe`** from the [magent-desktop](https://github.com/mmilde-tech/magent-desktop) `release/` folder.
2. Double-click the setup wizard → Start menu **mAgent Desktop**.
3. On first connect, pick your **workspace folder** (your app project, not necessarily the magent repo).

Full walkthrough: [magent-desktop SETUP_GUIDE.html](https://github.com/mmilde-tech/magent-desktop/blob/main/SETUP_GUIDE.html) (offline: open the file from a clone).

## Developers — layout

Clone both repos as siblings on disk (names are up to you):

```text
your-dev-folder\
  magent\           ← terminal CLI + agent core (this repo)
  magent-desktop\  ← Electron + bridge; build the installer here
```

```powershell
cd path\to\magent-desktop
.\scripts\setup.ps1          # once — uses ..\magent\.venv when present
npm run dev                  # hot reload
.\scripts\Build-Installer.ps1  # → release\mAgent-Desktop-Setup-*.exe
```

See magent-desktop **docs/ARCHITECTURE.md**, **docs/CORE_SYNC.md**, **docs/INSTALL-WINDOWS.md**.

## Desktop UI highlights

- **Agent / Ask / Plan** and **Read only / Edit / Full** — same modes as `/act`, `/ask`, `/plan`, `/permissions`.
- **Sessions sidebar**, workspace filter, **incognito** (`priv-*` sessions).
- **Files + Monaco** peek, **Ctrl+K** command palette, **Shift+Enter** multiline prompt.
- **Settings** — essential + advanced (`SETTING_REGISTRY`), shared with terminal via `.local-agent/ui_settings.json`.
- **Settings → MCP** — add servers with a form or by pasting JSON from Cursor / Claude Code, sign in through the browser, and switch single tools on or off. Same servers as `/mcp` in the terminal — [MCP.md](MCP.md).
- **Reading outside the workspace** — the same Allow/Deny prompt as the terminal, with the full path.
- **Internet button** in the header (Private / Ask / On) and **Settings → Internet** with the activity log — the
  same switch as `/internet` in the terminal; online actions are approved in the normal dialog — [PRIVACY.md](PRIVACY.md).
- **Stop** cancels the turn; bridge serializes one turn at a time (no overlap with recovery).

## When to use which edition

| Prefer terminal | Prefer Desktop |
|-----------------|----------------|
| SSH, minimal UI, scripting | Click-to-install, mouse-driven workflow |
| Windows Terminal + Textual | Monaco, file tree, familiar “IDE chat” layout |
| Always in a shell already | Want Start menu app without opening PowerShell |

Updates: `git pull` **magent** for core behavior; reinstall or run a newer **Desktop setup exe** for UI/bridge changes. The MCP panel needs both: a current **magent** folder and a Desktop build that has the panel (0.3.53 or newer).