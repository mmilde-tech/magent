# mAgent Kit (portable install)

**Goal:** one folder on disk (**`KIT_ROOT`** — you choose the path), no `setx`, movable USB drives OK. Drop GGUF files in known subfolders, run **`magent`** from any **project** directory (after one-time `install-cli.bat`).

Visual step-by-step: [`SETUP_GUIDE.html#install`](../SETUP_GUIDE.html#install).

## Layout

After `kit\setup-kit.ps1` (run once from `KIT_ROOT\magent`):

```text
KIT_ROOT\                     ← e.g. D:\magent-kit (no spaces in path)
  magent-kit.json
  Launch-Magent.cmd
  magent\                     ← git clone of this repo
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

1. **Python 3.11+** on PATH ([python.org](https://www.python.org/downloads/) — tick **Add to PATH**).
2. Clone mAgent into `KIT_ROOT\magent\` (example):

   ```powershell
   mkdir D:\magent-kit
   git clone https://github.com/mmilde-tech/magent.git D:\magent-kit\magent
   cd D:\magent-kit\magent
   ```

3. **Kit layout** — from that folder:

   ```powershell
   powershell -ExecutionPolicy Bypass -File kit\setup-kit.ps1
   ```

   Creates `KIT_ROOT\magent-kit.json`, model folders, and `Launch-Magent.cmd`.

4. **llama.cpp binaries** (needs network):

   ```powershell
   powershell -ExecutionPolicy Bypass -File kit\bootstrap-llama.ps1
   ```

   Picks **CUDA** when `nvidia-smi` works, else **Vulkan**. Override: add `-Variant cpu` at the end of the command.

   > **Why `-ExecutionPolicy Bypass`?** Windows blocks `.ps1` scripts by default ("running scripts is disabled on this system"). This runs only this one script and does not change any system setting.

5. **Models** — copy GGUF files into `KIT_ROOT\models\coder\` and optionally `KIT_ROOT\models\vision\` (LM Studio or Hugging Face). You can also set full file paths in `magent-kit.json` instead of folders.

6. Run **`.\install-cli.bat`** once (adds `magent` to your user PATH). Open a **new** terminal.

7. First **`magent`** from a **project** folder creates `.venv`, installs deps, and starts both llama servers when vision files are present.

**Coder model (you choose):** mAgent works with any tool-capable **coder GGUF** your `llama-server` can load — not only the names below. Documented starting points (Hugging Face):

| RAM (rough) | Model | Download |
|-------------|--------|----------|
| ~16 GB | [Qwen2.5-Coder-7B](https://huggingface.co/unsloth/Qwen2.5-Coder-7B-Instruct-GGUF) | Single `.gguf` |
| ~24 GB+ | [Qwen3-Coder-30B](https://huggingface.co/unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF) | Single Q4 (~18 GB disk) |
| ~24 GB RAM/VRAM | [Qwen4-35B-A3B UD-IQ4_XS](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/main/UD-IQ4_XS) | **Two** shards (`00001-of-00002` + `00002-of-00002`); point kit at the `00001` file |

Other quants (DeepSeek Coder, etc.) are fine — set `coder_model` in `magent-kit.json` or `MAGENT_LLAMA_MODEL`. Run **`/model audit`** after download.

## Daily use

```bat
cd D:\projects\my-app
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