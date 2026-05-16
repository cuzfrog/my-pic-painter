# ComfyUI FLUX.1 Schnell GGUF — Automated Setup Instructions
> **Executor:** AI agent  
> **Shell:** Windows CMD  
> **Assumed state:** ComfyUI is already installed at `G:\workspace\comfy\ComfyUI`  
> **Venv:** `G:\workspace\comfy\.venv` (Python 3.12, ROCm PyTorch)  
> **ComfyUI must be STOPPED** before running these steps

---

## Overview

This instruction file does five things in order:
1. Install ComfyUI-GGUF custom node (via git clone + pip)
2. Install `huggingface_hub` CLI tool for model downloads
3. Download all required model files from Hugging Face
4. Generate a ready-to-use `workflow_api.json` (API format, pre-titled nodes)
5. Verify everything is in place

**Total download size: ~13 GB.** Steps 3 will take time on a typical connection.

---

## Pre-flight checks

Run these first. All must pass before proceeding.

```cmd
REM Check venv Python is 3.12
G:\workspace\comfy\.venv\Scripts\python.exe --version
```
**Expected:** `Python 3.12.x` — if not, stop and fix the venv.

```cmd
REM Check git is available
git --version
```
**Expected:** `git version 2.x.x` — if not, install from https://git-scm.com

```cmd
REM Check ComfyUI directory exists
dir G:\workspace\comfy\ComfyUI\main.py
```
**Expected:** file listed — if not, the ComfyUI path is wrong.

---

## Step 1 — Activate the venv

All subsequent commands assume the venv is active. Run this once:

```cmd
G:\workspace\comfy\.venv\Scripts\activate.bat
```

**Expected:** prompt prefix changes to `(.venv)`.

---

## Step 2 — Install ComfyUI-GGUF custom node

```cmd
cd G:\workspace\comfy\ComfyUI\custom_nodes
git clone https://github.com/city96/ComfyUI-GGUF.git
```

**Expected:** repository cloned into `custom_nodes\ComfyUI-GGUF\`

Install its Python dependency:

```cmd
pip install --upgrade gguf
```

**Expected:** `Successfully installed gguf-x.x.x` (or "already satisfied").

Verify the node files exist:

```cmd
dir G:\workspace\comfy\ComfyUI\custom_nodes\ComfyUI-GGUF\nodes.py
```

**Expected:** file listed. If missing, the clone failed — retry.

---

## Step 3 — Install huggingface_hub (for model downloads)

```cmd
pip install --upgrade huggingface_hub
```

**Expected:** `Successfully installed huggingface-hub-x.x.x` (or already satisfied).

Verify the CLI is available:

```cmd
huggingface-cli --version
```

**Expected:** prints a version string.

---

## Step 4 — Create model directories

```cmd
mkdir G:\workspace\comfy\ComfyUI\models\unet
mkdir G:\workspace\comfy\ComfyUI\models\clip
mkdir G:\workspace\comfy\ComfyUI\models\vae
```

These may already exist — that is fine, `mkdir` will print an error but continue.

---

## Step 5 — Download model files

Download each file individually. Each command downloads one specific file to the correct folder.

> **Note:** These are large files. Do not interrupt downloads mid-way.
> Re-running any command is safe — huggingface-cli skips files already downloaded.

### 5a — FLUX.1 Schnell transformer (GGUF Q5_K_S, ~7 GB)

```cmd
huggingface-cli download city96/FLUX.1-schnell-gguf ^
    flux1-schnell-Q5_K_S.gguf ^
    --local-dir G:\workspace\comfy\ComfyUI\models\unet
```

**Expected:** progress bar, then `Download complete.`  
**Verify:**
```cmd
dir G:\workspace\comfy\ComfyUI\models\unet\flux1-schnell-Q5_K_S.gguf
```

### 5b — T5-XXL text encoder (GGUF Q5_K_M, ~5 GB)

```cmd
huggingface-cli download city96/t5-v1_1-xxl-encoder-gguf ^
    t5-v1_1-xxl-encoder-Q5_K_M.gguf ^
    --local-dir G:\workspace\comfy\ComfyUI\models\clip
```

**Verify:**
```cmd
dir G:\workspace\comfy\ComfyUI\models\clip\t5-v1_1-xxl-encoder-Q5_K_M.gguf
```

### 5c — CLIP-L text encoder (~250 MB)

```cmd
huggingface-cli download comfyanonymous/flux_text_encoders ^
    clip_l.safetensors ^
    --local-dir G:\workspace\comfy\ComfyUI\models\clip
```

**Verify:**
```cmd
dir G:\workspace\comfy\ComfyUI\models\clip\clip_l.safetensors
```

### 5d — FLUX VAE (~335 MB)

```cmd
huggingface-cli download black-forest-labs/FLUX.1-schnell ^
    ae.safetensors ^
    --local-dir G:\workspace\comfy\ComfyUI\models\vae
```

Then rename it (ComfyUI expects this exact name):

```cmd
rename G:\workspace\comfy\ComfyUI\models\vae\ae.safetensors flux_ae.safetensors
```

**Verify:**
```cmd
dir G:\workspace\comfy\ComfyUI\models\vae\flux_ae.safetensors
```

---

## Step 6 — Write workflow_api.json

Run this Python one-liner to write the complete workflow JSON directly to disk.
This is a FLUX Schnell GGUF text-to-image workflow with nodes pre-titled
`positive` and `negative` so the voice app can inject prompts correctly.

```cmd
G:\workspace\comfy\.venv\Scripts\python.exe -c ^
"import json; w={\"1\":{\"class_type\":\"UnetLoaderGGUF\",\"inputs\":{\"unet_name\":\"flux1-schnell-Q5_K_S.gguf\"},\"_meta\":{\"title\":\"UNET Loader (GGUF)\"}},\"2\":{\"class_type\":\"DualCLIPLoaderGGUF\",\"inputs\":{\"clip_name1\":\"t5-v1_1-xxl-encoder-Q5_K_M.gguf\",\"clip_name2\":\"clip_l.safetensors\",\"type\":\"flux\"},\"_meta\":{\"title\":\"DualCLIP Loader (GGUF)\"}},\"3\":{\"class_type\":\"VAELoader\",\"inputs\":{\"vae_name\":\"flux_ae.safetensors\"},\"_meta\":{\"title\":\"Load VAE\"}},\"4\":{\"class_type\":\"CLIPTextEncode\",\"inputs\":{\"text\":\"a beautiful landscape\",\"clip\":[\"2\",0]},\"_meta\":{\"title\":\"positive\"}},\"5\":{\"class_type\":\"CLIPTextEncode\",\"inputs\":{\"text\":\"blurry, ugly, bad anatomy, watermark, text, nsfw\",\"clip\":[\"2\",0]},\"_meta\":{\"title\":\"negative\"}},\"6\":{\"class_type\":\"EmptyLatentImage\",\"inputs\":{\"width\":1024,\"height\":1024,\"batch_size\":1},\"_meta\":{\"title\":\"Empty Latent Image\"}},\"7\":{\"class_type\":\"KSampler\",\"inputs\":{\"seed\":42,\"steps\":4,\"cfg\":1.0,\"sampler_name\":\"euler\",\"scheduler\":\"simple\",\"denoise\":1.0,\"model\":[\"1\",0],\"positive\":[\"4\",0],\"negative\":[\"5\",0],\"latent_image\":[\"6\",0]},\"_meta\":{\"title\":\"KSampler\"}},\"8\":{\"class_type\":\"VAEDecode\",\"inputs\":{\"samples\":[\"7\",0],\"vae\":[\"3\",0]},\"_meta\":{\"title\":\"VAE Decode\"}},\"9\":{\"class_type\":\"SaveImage\",\"inputs\":{\"filename_prefix\":\"flux_schnell\",\"images\":[\"8\",0]},\"_meta\":{\"title\":\"Save Image\"}}}; open('G:/workspace/comfy/voice_to_image/workflow_api.json','w').write(json.dumps(w,indent=2))"
```

**Verify the file was written:**
```cmd
dir G:\workspace\comfy\voice_to_image\workflow_api.json
```

**Expected:** file listed, size > 0.

---

## Step 7 — Final file verification

Run this to confirm all required files are present:

```cmd
dir G:\workspace\comfy\ComfyUI\models\unet\flux1-schnell-Q5_K_S.gguf
dir G:\workspace\comfy\ComfyUI\models\clip\t5-v1_1-xxl-encoder-Q5_K_M.gguf
dir G:\workspace\comfy\ComfyUI\models\clip\clip_l.safetensors
dir G:\workspace\comfy\ComfyUI\models\vae\flux_ae.safetensors
dir G:\workspace\comfy\ComfyUI\custom_nodes\ComfyUI-GGUF\nodes.py
dir G:\workspace\comfy\voice_to_image\workflow_api.json
```

**All six must be listed.** If any are missing, re-run the relevant step above.

---

## Step 8 — Test it

Start ComfyUI and confirm it loads without errors:

```cmd
cd G:\workspace\comfy\ComfyUI
python main.py --listen 0.0.0.0 --port 8188 --use-pytorch-cross-attention --disable-pinned-memory
```

Watch the terminal for these lines (confirm they appear):

```
Import ComfyUI-GGUF successful
To see the GUI go to: http://0.0.0.0:8188
```

If `Import ComfyUI-GGUF` does NOT appear, the node installation in Step 2 failed.
Re-run Step 2, then restart ComfyUI.

Open `http://127.0.0.1:8188` in a browser. The canvas should be empty (no red error nodes).
Load the workflow by dragging `workflow_api.json` onto the canvas, or via
**Load → Browse** to the file. The nodes should render without red borders.

Queue one test generation:
- In the `positive` node, type any prompt (e.g. `a cat on the moon`)
- Click **Queue Prompt**
- Watch the terminal — generation should complete in ~10–30 seconds
- The image appears in `G:\workspace\comfy\ComfyUI\output\`

---

## Troubleshooting

### `Import ComfyUI-GGUF` not seen on startup
Re-clone: delete the folder and redo Step 2.
```cmd
rmdir /s /q G:\workspace\comfy\ComfyUI\custom_nodes\ComfyUI-GGUF
```

### `UnetLoaderGGUF` node appears red in browser
The GGUF node is not installed. Repeat Step 2 and restart ComfyUI.

### Hugging Face download fails / 401 error
Some repos may need a free HF account token for `FLUX.1-schnell` (gated model).
Log in first:
```cmd
huggingface-cli login
```
Paste your token from https://huggingface.co/settings/tokens then re-run the download.

### Download interrupted / incomplete file
Re-run the same `huggingface-cli download` command — it resumes from where it stopped.

### `flux_ae.safetensors` rename fails (file already exists)
The rename already happened on a previous run. Skip it.

### KSampler settings for FLUX Schnell
FLUX Schnell requires specific settings — the workflow_api.json above already has them:
- `steps`: 4 (not 20 — Schnell is a distilled 4-step model)
- `cfg`: 1.0 (Schnell ignores CFG; must be 1.0)
- `scheduler`: simple
- `sampler_name`: euler

Do not change steps or cfg when using this workflow or quality will degrade.

---

## What was set up

```
G:\workspace\comfy\
├── ComfyUI\
│   ├── custom_nodes\
│   │   └── ComfyUI-GGUF\          ← GGUF loader node (city96)
│   └── models\
│       ├── unet\
│       │   └── flux1-schnell-Q5_K_S.gguf    (~7 GB)
│       ├── clip\
│       │   ├── t5-v1_1-xxl-encoder-Q5_K_M.gguf  (~5 GB)
│       │   └── clip_l.safetensors              (~250 MB)
│       └── vae\
│           └── flux_ae.safetensors             (~335 MB)
└── voice_to_image\
    └── workflow_api.json           ← ready for the voice app
```