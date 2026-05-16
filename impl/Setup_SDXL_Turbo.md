# Setup SDXL Turbo — ComfyUI Agent Instructions
> **Executor:** AI agent  
> **Shell:** Windows CMD  
> **ComfyUI path:** `G:\workspace\comfy\ComfyUI`  
> **Venv:** `G:\workspace\comfy\.venv`  
> **ComfyUI must be STOPPED** before running these steps

---

## Step 1 — Copy the model file

```cmd
copy A:\sd_xl_turbo_1.0_fp16.safetensors G:\workspace\comfy\ComfyUI\models\checkpoints\sd_xl_turbo_1.0_fp16.safetensors
```

**Verify:**
```cmd
dir G:\workspace\comfy\ComfyUI\models\checkpoints\sd_xl_turbo_1.0_fp16.safetensors
```

**Expected:** file listed, size ~6.5 GB. If missing or zero bytes, the copy failed — retry.

---

## Step 2 — Activate the venv

```cmd
G:\workspace\comfy\.venv\Scripts\activate.bat
```

**Expected:** prompt prefix changes to `(.venv)`.

---

## Step 3 — Write workflow_api.json

This writes a complete SDXL Turbo API-format workflow with nodes pre-titled
`positive` and `negative` so the voice app can inject prompts without any
manual node renaming. Settings are tuned for SDXL Turbo (4 steps, CFG 1.0).

```cmd
G:\workspace\comfy\.venv\Scripts\python.exe -c "import json; w={\"1\":{\"class_type\":\"CheckpointLoaderSimple\",\"inputs\":{\"ckpt_name\":\"sd_xl_turbo_1.0_fp16.safetensors\"},\"_meta\":{\"title\":\"Load Checkpoint\"}},\"2\":{\"class_type\":\"CLIPTextEncode\",\"inputs\":{\"text\":\"a beautiful painting\",\"clip\":[\"1\",1]},\"_meta\":{\"title\":\"positive\"}},\"3\":{\"class_type\":\"CLIPTextEncode\",\"inputs\":{\"text\":\"blurry, ugly, bad anatomy, watermark, text, nsfw\",\"clip\":[\"1\",1]},\"_meta\":{\"title\":\"negative\"}},\"4\":{\"class_type\":\"EmptyLatentImage\",\"inputs\":{\"width\":512,\"height\":512,\"batch_size\":1},\"_meta\":{\"title\":\"Empty Latent Image\"}},\"5\":{\"class_type\":\"KSampler\",\"inputs\":{\"seed\":42,\"steps\":4,\"cfg\":1.0,\"sampler_name\":\"euler_ancestral\",\"scheduler\":\"karras\",\"denoise\":1.0,\"model\":[\"1\",0],\"positive\":[\"2\",0],\"negative\":[\"3\",0],\"latent_image\":[\"4\",0]},\"_meta\":{\"title\":\"KSampler\"}},\"6\":{\"class_type\":\"VAEDecode\",\"inputs\":{\"samples\":[\"5\",0],\"vae\":[\"1\",2]},\"_meta\":{\"title\":\"VAE Decode\"}},\"7\":{\"class_type\":\"SaveImage\",\"inputs\":{\"filename_prefix\":\"sdxl_turbo\",\"images\":[\"6\",0]},\"_meta\":{\"title\":\"Save Image\"}}}; open('G:/workspace/comfy/voice_to_image/workflow_api.json','w').write(json.dumps(w,indent=2))"
```

**Verify:**
```cmd
dir G:\workspace\comfy\voice_to_image\workflow_api.json
```

**Expected:** file listed, size > 0.

---

## Step 4 — Final verification

```cmd
dir G:\workspace\comfy\ComfyUI\models\checkpoints\sd_xl_turbo_1.0_fp16.safetensors
dir G:\workspace\comfy\voice_to_image\workflow_api.json
```

Both must be listed. If either is missing, re-run the relevant step.

---

## Step 5 — Test it

Start ComfyUI:

```cmd
cd G:\workspace\comfy\ComfyUI
python main.py --listen 0.0.0.0 --port 8188 --use-pytorch-cross-attention --disable-pinned-memory
```

Open `http://127.0.0.1:8188` in a browser. Drag `workflow_api.json` onto the
canvas — all nodes should render without red borders.

Queue a test generation:
- In the `positive` node, type any prompt (e.g. `a cat wearing a hat`)
- Click **Queue Prompt**
- Image should appear in `G:\workspace\comfy\ComfyUI\output\` within ~5–10 seconds

---

## Key settings (do not change)

| Setting | Value | Reason |
|---|---|---|
| `steps` | 4 | SDXL Turbo is distilled for exactly 4 steps |
| `cfg` | 1.0 | Turbo ignores CFG; anything above 1 degrades quality |
| `sampler` | euler_ancestral | Best results with Turbo |
| `scheduler` | karras | Best results with Turbo |
| `resolution` | 512×512 | Turbo's native resolution; 768×768 also works |