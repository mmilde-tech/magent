# mAgent Kit (portable install)

**Goal:** one folder on disk, no `setx`, movable USB paths. Drop GGUF files in known places, run **`magent`** from any project directory (after one-time `install-cli.bat`).

mAgent was built with substantial help from **Cursor AI** ([Cursor](https://cursor.com) editor).

## Layout

After `kit\setup-kit.ps1` (run once from the magent repo):

```text
C:\tools\magent-kit\          ← kit root (no spaces recommended)
  magent-kit.json
  Launch-Magent.cmd
  magent\                     ← git clone / copy of this repo
  runtime\
    llama\
      llama-server.exe        ← kit\bootstrap-llama.ps1
  models\
    coder\
      …Qwen3-Coder….gguf       ← any single Coder .gguf (or fix path in JSON)
    vision\
      …Qwen2.5-VL….gguf
      mmproj-model-f16.gguf
```

## One-time setup

1. **Python 3.11+** on PATH.
2. Clone or copy mAgent into `magent-kit\magent\`.
3. From PowerShell:

   ```powershell
   cd C:\tools\magent-kit\magent
   .\kit\setup-kit.ps1
   ```

   Creates `..\magent-kit.json`, folders, and `Launch-Magent.cmd` in the kit root.

4. **llama.cpp binaries** (needs network):

   ```powershell
   cd C:\tools\magent-kit\magent
   .\kit\bootstrap-llama.ps1
   ```

   Picks **CUDA** when `nvidia-smi` works, else **Vulkan**. Override: `-Variant cpu`.

5. **Models** — copy GGUF files into `models\coder\` and `models\vision\` (LM Studio or Hugging Face downloads). You can also set full file paths in `magent-kit.json` instead of folders.

6. From `magent\`, run **`.\install-cli.bat`** once (adds `magent` to your user PATH). Open a **new** terminal.

7. First **`magent`** from a project folder creates `.venv`, installs deps, and starts both llama servers when vision files are present.

## Daily use

```bat
cd C:\projects\my-site
magent
```

`magent.cmd` remembers the folder you launched from; `run.bat` picks up **`MAGENT_KIT_ROOT`** when `magent-kit.json` sits in the parent folder.

**Note:** `Launch-Magent.cmd` in the kit root is the same launcher for scripts or before PATH is set — you do not need it for daily work once `magent` works everywhere.

## `magent-kit.json`

| Key | Meaning |
|-----|---------|
| `llama_server` | Relative or absolute path to `llama-server.exe` |
| `coder_model` | `.gguf` file **or** folder (first `*Coder*` / `*qwen*` `.gguf` wins) |
| `vision_model` | VLM `.gguf` or `models/vision` folder |
| `vision_mmproj` | Optional; default `mmproj-model-f16.gguf` next to the VLM file |

Process environment variables (`MAGENT_LLAMA_SERVER`, etc.) **override** the kit file — useful for experiments.

Copy [`kit/magent-kit.example.json`](../kit/magent-kit.example.json) as a template.

## Health

- **`/doctor`** — lists kit root and whether each path exists.
- Missing llama or models — see [LLAMA_SERVER.md](LLAMA_SERVER.md) troubleshooting.

## Advanced

- Kit JSON inside **`magent\magent-kit.json`** (single-folder dev layout) also works.
- **`MAGENT_KIT_ROOT`** — point at the folder that contains `magent-kit.json`.
- Manual llama install — skip bootstrap; put binaries in `runtime\llama\` yourself ([LLAMA_SERVER.md](LLAMA_SERVER.md) Step 1).

Classic **setx** setup remains supported when you do not use a kit.