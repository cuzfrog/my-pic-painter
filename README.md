# 🎨 Dream Painter — Voice to Image

A kid-friendly local app that lets children speak a description and watch
ComfyUI generate the image. No cloud, no API keys, fully offline.

---

## How It Works

```
Mic → faster-whisper (CPU) → transcript → ComfyUI API → image → browser
```

- **faster-whisper** runs on CPU so your GPU stays free for ComfyUI
- **Flask** serves a colourful browser UI on port 5199
- Talks to your already-running ComfyUI on port 8188

---

## Setup (one-time)

### 1. Install dependencies into your ComfyUI venv

```cmd
G:\workspace\comfy\.venv\Scripts\activate.bat
pip install flask faster-whisper sounddevice numpy scipy
```

> `faster-whisper` will download the Whisper model (~150 MB for `small`)
> on first run and cache it in `%USERPROFILE%\.cache\huggingface\hub`.

### 2. Export your ComfyUI workflow in API format

1. Open ComfyUI at `http://127.0.0.1:8188`
2. Set up (or load) the workflow you want to use for image generation
3. Click the ⚙️ gear icon → enable **"Dev Mode Options"**
4. Click **"Save (API Format)"** — save as `workflow_api.json`
5. Place `workflow_api.json` in the same folder as `app.py`

### 3. Name your prompt nodes (important!)

In your workflow, right-click the **positive** CLIP Text Encode node → **"Title"** → set title to exactly:

```
positive
```

Do the same for the negative node, naming it:

```
negative
```

This lets the app inject your spoken prompt into the correct node.
If the nodes are not titled, the app falls back to the first CLIPTextEncode it finds.

---

## Running

Make sure ComfyUI is running first (`start.bat`), then:

```cmd
G:\workspace\comfy\.venv\Scripts\activate.bat
cd G:\workspace\comfy\voice_to_image
python app.py
```

Open a browser (on any device on your LAN) to:

```
http://<PC-IP>:5199
```

Or locally:

```
http://127.0.0.1:5199
```

---

## Usage for kids

1. Choose how long to speak (3–10 seconds)
2. Tap the big red **🎤 Tap & Talk!** button
3. Say what you want to see — e.g. *"a blue dinosaur eating pizza on a spaceship"*
4. Wait for ComfyUI to paint the picture (10–60 seconds depending on your workflow)
5. Tap again to make another one!

---

## Configuration

Edit the top of `app.py` to change:

| Variable | Default | Notes |
|---|---|---|
| `COMFYUI_URL` | `http://127.0.0.1:8188` | Change if ComfyUI is on another port |
| `WHISPER_MODEL` | `small` | `tiny` (fastest) → `large-v3` (most accurate) |
| `WHISPER_DEVICE` | `cpu` | Keep `cpu` so GPU stays free for ComfyUI |
| `NEGATIVE_PROMPT` | (preset) | Edit to match your workflow's negative style |
| `MAX_RECORD_SECS` | `10` | Safety cap on recording length |

---

## Troubleshooting

**"Can't reach ComfyUI"**  
→ Make sure ComfyUI is running and launched with `--listen 0.0.0.0`

**"workflow_api.json not found"**  
→ Export from ComfyUI (Dev Mode → Save API Format) and place in the same folder as `app.py`

**Mic not working / silence**  
→ Check Windows mic permissions: Settings → Privacy → Microphone → allow apps  
→ Set the correct default mic in Windows Sound settings

**Transcription is wrong**  
→ Try `WHISPER_MODEL = "medium"` for better accuracy (slower, ~500 MB)

**Image takes too long**  
→ Reduce steps in your ComfyUI workflow (e.g. 20 → 10 for SDXL Turbo)
