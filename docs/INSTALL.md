# Installing mAgent

mAgent runs on **Windows 10/11** and **Linux**; **macOS on Apple Silicon** works as a preview (official
support follows 1.0). Everything runs on your own computer — no account, no cloud.

- [One-command install](#one-command-install)
- [What gets installed where](#what-gets-installed-where)
- [`magent setup` options](#magent-setup-options)
- [Other ways to install](#other-ways-to-install)
- [Update and uninstall](#update-and-uninstall)
- [Troubleshooting](#troubleshooting)
- [Testing checklist (macOS / Linux testers)](#testing-checklist-macos--linux-testers)

## One-command install

| System | Open | Paste |
|--------|------|-------|
| Windows | PowerShell | `irm https://raw.githubusercontent.com/mmilde-tech/magent/main/install.ps1 \| iex` |
| Linux, macOS | Terminal | `curl -fsSL https://raw.githubusercontent.com/mmilde-tech/magent/main/install.sh \| sh` |

The installer:

1. finds **Python 3.11+** (Windows: offers `winget install Python.Python.3.12` if missing; Linux/macOS:
   prints the exact install command for your system);
2. creates a private virtual environment and installs mAgent into it — nothing is installed system-wide and
   no administrator rights (`sudo`) are needed;
3. adds the `magent` command (Windows: user PATH; Linux/macOS: `~/.local/bin`, and offers to add that to your
   shell profile if it is not on PATH yet);
4. runs **`magent setup`**, which detects your memory and graphics card, downloads the matching official
   llama.cpp build and a model that fits, and saves the settings. Every download is checked against the
   SHA-256 checksum that GitHub / Hugging Face publish for it.

Then open a **new** terminal in a project folder and run `magent`.

## What gets installed where

| | Windows | Linux | macOS |
|---|---|---|---|
| Program (venv) | `%LOCALAPPDATA%\mAgent\venv` | `~/.local/share/magent/venv` | `~/.local/share/magent/venv` |
| `magent` command | `%LOCALAPPDATA%\mAgent\bin\magent.cmd` | `~/.local/bin/magent` | `~/.local/bin/magent` |
| Settings, sessions, backups | `%LOCALAPPDATA%\mAgent` | `~/.local/state/magent` | `~/Library/Application Support/mAgent` |
| `config.toml` (from setup) | `%LOCALAPPDATA%\mAgent\config.toml` | `~/.config/magent/config.toml` | `~/Library/Application Support/mAgent/config.toml` |
| llama.cpp + models | `%LOCALAPPDATA%\mAgent\llama`, `…\models` | `~/.local/share/magent/llama`, `…/models` | `~/Library/Application Support/mAgent/llama`, `…/models` |
| Per-project notes, skills | `<project>/.local-agent/` | same | same |

Overrides: `MAGENT_HOME` (installer venv folder), `MAGENT_AGENT_STATE_DIR`, `MAGENT_DATA_DIR`,
`MAGENT_CONFIG_FILE`. Any `MAGENT_*` environment variable takes precedence over `config.toml`.

## `magent setup` options

Run `magent setup` again at any time — to change the model, after a GPU upgrade, or to continue a download
that was interrupted (downloads resume).

| Option | Meaning |
|--------|---------|
| `--yes` | accept the recommendations, ask nothing |
| `--model 3b\|7b\|30b` | pick a model from the list (sizes: 1.8 / 4.4 / 17 GB) |
| `--model /path/to/file.gguf` | use a model file you already have |
| `--llama-server /path/to/llama-server` | use your own llama.cpp build (e.g. `brew install llama.cpp`) |
| `--variant linux-cuda` | force a llama.cpp build: `win-cuda`, `win-vulkan`, `win-cpu`, `macos-metal`, `linux-vulkan`, `linux-cuda`, `linux-cpu` (+ `-arm64` variants) |
| `--models-dir DIR` | store model files somewhere else (e.g. a bigger disk) |
| `--ctx 65536` | context size for llama-server |
| `--no-download` | only use what is already installed |

Which llama.cpp build is chosen automatically:

| Computer | Build |
|----------|-------|
| Windows + NVIDIA | CUDA 12.4 (with its runtime DLLs) |
| Windows, other GPU | Vulkan |
| Apple Silicon Mac | Metal |
| Intel Mac | none — install with `brew install llama.cpp`, setup then finds it |
| Linux with Vulkan driver | Vulkan (NVIDIA, AMD and Intel GPUs) |
| Linux without Vulkan | CPU (for NVIDIA + CUDA use `--variant linux-cuda`, ~800 MB) |

GPU layers and MoE expert placement are left to llama.cpp's automatic fitting (`--fit`, on by default), so
the same settings work on a 4 GB GPU, a 24 GB GPU and a Mac.

## Other ways to install

**From a git checkout** (developers, or if you want to read everything first):

```sh
git clone https://github.com/mmilde-tech/magent.git
cd magent
./install.sh                                              # Linux / macOS
powershell -ExecutionPolicy Bypass -File install.ps1     # Windows
```

The installer then installs this checkout instead of downloading it.

**Developer install** (editable, runs the code in place):

```sh
python -m venv .venv
.venv/bin/pip install -e ".[dev]"      # Windows: .venv\Scripts\pip install -e ".[dev]"
.venv/bin/magent setup
```

**Portable kit** (Windows, USB stick, no install): [MAGENT_KIT.md](MAGENT_KIT.md).
**LM Studio** instead of llama.cpp: [QUICKSTART.md](QUICKSTART.md).
**mAgent Desktop** (window app, Windows): [magent-desktop](https://github.com/mmilde-tech/magent-desktop).

Optional extras: browser checks for web pages (`MAGENT_WITH_BROWSER=1` before running the installer, or later
`<venv python> -m pip install playwright && <venv python> -m playwright install chromium` — `magent doctor`
prints the exact command).

## Update and uninstall

**Update:** run the install command again. Settings, sessions and downloaded models are kept.

**Uninstall:**

| | Remove |
|---|---|
| Windows | `%LOCALAPPDATA%\mAgent\venv` and `%LOCALAPPDATA%\mAgent\bin` (+ remove that folder from your user PATH). Delete all of `%LOCALAPPDATA%\mAgent` to also remove settings, sessions and models. |
| Linux / macOS | `rm -rf ~/.local/share/magent ~/.local/bin/magent` — add `~/.local/state/magent ~/.config/magent` (Linux) or `~/Library/Application\ Support/mAgent` (macOS) to also remove settings and sessions. |

## Troubleshooting

Start with **`magent doctor`** — it checks Python, config, llama-server, the model file, the server and
optional tools, and prints a fix for each problem.

| Problem | Fix |
|---------|-----|
| `magent: command not found` | Open a **new** terminal. Linux/macOS: make sure `~/.local/bin` is on PATH (the installer prints the line to add). |
| Debian/Ubuntu: "venv module is missing" | `sudo apt-get install -y python3-venv` (or `python3.12-venv`), then run the installer again. |
| Download stopped | Run `magent setup` again — it continues where it stopped. |
| "Checksum mismatch" | The file was corrupted in transit; run `magent setup` again (the broken file was deleted). |
| Model loads very slowly / out of memory | Pick a smaller model: `magent setup --model 7b` (or `3b`). |
| Intel Mac | `brew install llama.cpp`, then `magent setup`. |
| You already set `MAGENT_LLAMA_*` variables (older installs) | They take precedence over `config.toml`; setup tells you which. Remove them to use the setup values. |

## Testing checklist (macOS / Linux testers)

Please report the results (and attach `magent doctor --json`) in a GitHub issue:

1. Run the one-command install. Note the time it took and any error.
2. `magent --version` and `magent doctor` — copy the output.
3. In an empty folder: `magent`, then ask *"Create a small web page with a button that counts clicks."*
   Does it finish with the checks passing? How long did the first answer take?
4. Ask *"Run the tests"* in a Python project (allow the command) — does the shell confirm dialog work?
5. `/exit`, then check that no `llama-server` process is left running (`ps aux | grep llama-server`).
6. Your hardware: CPU, RAM, GPU, OS version.
