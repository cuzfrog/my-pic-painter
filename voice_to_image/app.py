"""
Voice to Image - Kids' voice-driven ComfyUI frontend
-----------------------------------------------------
Requirements (install into your ComfyUI .venv):
    pip install flask faster-whisper sounddevice numpy scipy

Usage:
    python app.py
    Open http://127.0.0.1:5199 in a browser

ComfyUI must be running at http://127.0.0.1:8188 with --listen
Export a workflow in API format from ComfyUI and save as workflow_api.json
in the same folder as this script. The workflow must have nodes titled:
  - "positive"  (CLIP Text Encode for positive prompt)
  - "negative"  (CLIP Text Encode for negative prompt)
See README in this folder for how to export the workflow.
"""

import io
import json
import os
import random
import sys
import tempfile
import threading
import time
import uuid
import wave

# Fix OpenMP conflict between PyTorch and faster-whisper
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

import numpy as np
import requests
import sounddevice as sd
from faster_whisper import WhisperModel
from flask import Flask, Response, jsonify, render_template, request, send_from_directory

# Ensure console can handle emoji
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ── Configuration ────────────────────────────────────────────────────────────

COMFYUI_URL      = "http://127.0.0.1:8188"
WHISPER_MODEL    = "medium"       # tiny | base | small | medium | large-v3
WHISPER_DEVICE   = "cpu"          # keep on CPU so GPU is free for ComfyUI
WHISPER_COMPUTE  = "int8"         # int8 is fast and small on CPU
SAMPLE_RATE      = 16000          # Hz — Whisper expects 16 kHz
MAX_RECORD_SECS  = 10             # safety cap on recording length
NEGATIVE_PROMPT  = "blurry, ugly, bad anatomy, watermark, text, nsfw, violence, scary"
WORKFLOW_FILE    = os.path.join(os.path.dirname(__file__), "SDXL_Turbo_api.json")

# ── App & global state ───────────────────────────────────────────────────────

app = Flask(__name__)

state = {
    "status": "idle",       # idle | recording | transcribing | generating | done | error
    "transcript": "",
    "image_url": None,
    "message": "Ready!",
    "uploaded": False,       # whether a custom image has been uploaded
}
state_lock = threading.Lock()

# Load Whisper once at startup (downloads model on first run, ~150 MB for small)
print(f"[whisper] Loading '{WHISPER_MODEL}' model on {WHISPER_DEVICE} ({WHISPER_COMPUTE})…")
whisper = WhisperModel(WHISPER_MODEL, device=WHISPER_DEVICE, compute_type=WHISPER_COMPUTE)
print("[whisper] Model ready.")


# ── Helpers ──────────────────────────────────────────────────────────────────

def set_state(**kwargs):
    with state_lock:
        state.update(kwargs)


def load_workflow():
    if not os.path.exists(WORKFLOW_FILE):
        raise FileNotFoundError(
            f"workflow_api.json not found at {WORKFLOW_FILE}.\n"
            "Export your ComfyUI workflow via Settings → Enable Dev Mode → Save (API Format)."
        )
    with open(WORKFLOW_FILE) as f:
        return json.load(f)


def find_node_by_title(workflow, title):
    """Find a node ID by its _meta.title field."""
    for node_id, node in workflow.items():
        meta_title = node.get("_meta", {}).get("title", "")
        if meta_title.lower() == title.lower():
            return node_id
    return None


def find_node_by_class(workflow, class_type):
    """Find a node ID by its class_type field."""
    for node_id, node in workflow.items():
        if node.get("class_type") == class_type:
            return node_id
    return None


def _ensure_placeholder():
    """Upload a tiny valid PNG so LoadImage never fails with 'file not found'."""
    import struct, zlib
    def _make_png(w, h, r, g, b):
        # Build a minimal RGBA PNG
        def chunk(ctype, data):
            c = ctype + data
            return struct.pack('>I', len(data)) + c + struct.pack('>I', zlib.crc32(c) & 0xFFFFFFFF)
        raw = b''
        for y in range(h):
            raw += b'\x00'  # filter none
            for x in range(w):
                raw += bytes([r, g, b, 255])
        ihdr = struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0)
        return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')

    png_bytes = _make_png(1, 1, 128, 128, 128)
    try:
        requests.post(
            f"{COMFYUI_URL}/upload/image",
            files={"image": ("placeholder.png", io.BytesIO(png_bytes), "image/png")},
            data={"overwrite": "true"},
            timeout=5,
        )
    except Exception:
        pass  # ComfyUI may not be up yet; that's okay


def submit_to_comfyui(prompt_text):
    """Inject prompt into workflow and POST to ComfyUI. Returns image bytes."""
    workflow = load_workflow()

    # Inject positive prompt
    pos_id = find_node_by_title(workflow, "positive")
    if pos_id:
        workflow[pos_id]["inputs"]["text"] = prompt_text
    else:
        # Fallback: find first CLIPTextEncode node
        pos_id = find_node_by_class(workflow, "CLIPTextEncode")
        if pos_id:
            workflow[pos_id]["inputs"]["text"] = prompt_text

    # Inject negative prompt
    neg_id = find_node_by_title(workflow, "negative")
    if neg_id:
        workflow[neg_id]["inputs"]["text"] = NEGATIVE_PROMPT

    # Decide: img2img (if a source image is available) or txt2img (from scratch)
    ksampler_id = find_node_by_class(workflow, "KSampler")
    if not ksampler_id:
        raise RuntimeError("No KSampler node found in workflow")

    use_img2img = state.get("uploaded", False)
    source_path = None

    if use_img2img:
        # Find the best image: prefer last generated (incremental chain), else user upload
        for candidate in ["last_image.png", "uploaded_image.jpg"]:
            path = os.path.join(tempfile.gettempdir(), candidate)
            if os.path.exists(path):
                source_path = path
                break

    # Look up the img2img nodes (now always present in the JSON)
    load_img_id = (
        find_node_by_title(workflow, "Load Image")
        or find_node_by_class(workflow, "LoadImage")
    )
    vae_encode_id = (
        find_node_by_title(workflow, "VAE Encode")
        or find_node_by_class(workflow, "VAEEncode")
    )

    if source_path is not None and load_img_id and vae_encode_id:
        # ── img2img / incremental mode ──
        source_name = os.path.basename(source_path)

        # Upload the source image to ComfyUI so LoadImage can find it
        with open(source_path, "rb") as f:
            requests.post(
                f"{COMFYUI_URL}/upload/image",
                files={"image": (source_name, f, "application/octet-stream")},
                data={"overwrite": "true"},
                timeout=10,
            )

        # Point LoadImage at the uploaded file
        workflow[load_img_id]["inputs"]["image"] = source_name

        # Wire KSampler latent_image → VAEEncode
        workflow[ksampler_id]["inputs"]["latent_image"] = [vae_encode_id, 0]
        workflow[ksampler_id]["inputs"]["denoise"] = 0.6

        # Ensure state reflects we're in incremental mode
        with state_lock:
            state["uploaded"] = True

    else:
        # ── txt2img mode: no source image, start from blank ──
        workflow[ksampler_id]["inputs"]["latent_image"] = ["4", 0]
        workflow[ksampler_id]["inputs"]["denoise"] = 1.0

        # Keep uploaded=False so the next call also starts fresh
        # (unless a generation later sets it to True for follow-up refinements)

    # Randomise seed to avoid cached results
    workflow[ksampler_id]["inputs"]["seed"] = random.randint(0, 2**32 - 1)

    client_id = str(uuid.uuid4())
    payload = {"prompt": workflow, "client_id": client_id}

    # Queue the prompt
    resp = requests.post(f"{COMFYUI_URL}/prompt", json=payload, timeout=10)
    resp.raise_for_status()
    prompt_id = resp.json()["prompt_id"]

    # Poll history until done (max 5 min)
    deadline = time.time() + 300
    while time.time() < deadline:
        time.sleep(2)
        hist = requests.get(f"{COMFYUI_URL}/history/{prompt_id}", timeout=10).json()
        if prompt_id in hist:
            outputs = hist[prompt_id].get("outputs", {})
            found_images = False
            for node_out in outputs.values():
                images = node_out.get("images", [])
                if images:
                    found_images = True
                    img = images[0]
                    params = {"filename": img["filename"], "subfolder": img.get("subfolder", ""), "type": img["type"]}
                    img_resp = requests.get(f"{COMFYUI_URL}/view", params=params, timeout=30)
                    img_resp.raise_for_status()
                    return img_resp.content
            if not found_images:
                # outputs exist but no images yet — keep polling
                continue

    raise RuntimeError("ComfyUI did not return an image within the timeout.")


def record_audio(duration=MAX_RECORD_SECS):
    """Record from default mic, return WAV bytes."""
    set_state(status="recording", message=f"Listening… (up to {duration}s)")
    try:
        frames = sd.rec(int(duration * SAMPLE_RATE), samplerate=SAMPLE_RATE, channels=1, dtype="float32")
        sd.wait()
    except sd.PortAudioError as e:
        raise RuntimeError(
            "Microphone could not be opened. Check Windows mic permissions and that no other app is using it."
        ) from e

    # Convert float32 → int16 WAV in memory
    pcm = (frames[:, 0] * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def run_pipeline(duration):
    """Full pipeline: record → transcribe → generate. Runs in a thread."""
    try:
        # 1. Record
        wav_bytes = record_audio(duration)

        # 2. Transcribe
        set_state(status="transcribing", message="Figuring out what you said…")
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp.write(wav_bytes)
            tmp_path = tmp.name
        try:
            segments, _ = whisper.transcribe(tmp_path, beam_size=5, language="en")
            transcript = " ".join(s.text for s in segments).strip()
        finally:
            os.unlink(tmp_path)

        if not transcript:
            set_state(status="error", message="Hmm, I didn't hear anything! Try again.")
            return

        set_state(transcript=transcript, message=f'You said: "{transcript}"')

        # 3. Generate
        set_state(status="generating", message="Drawing your picture… 🎨")
        image_bytes = submit_to_comfyui(transcript)

        # Save to static temp file the browser can load
        img_path = os.path.join(tempfile.gettempdir(), "last_image.png")
        with open(img_path, "wb") as f:
            f.write(image_bytes)

        set_state(status="done", image_url="/image", uploaded=True,
                  message=f'Here it is! "{transcript}"')

    except FileNotFoundError as e:
        set_state(status="error", message=f"Setup needed: {e}")
    except requests.exceptions.ConnectionError:
        set_state(status="error", message="Can't reach ComfyUI. Is it running on port 8188?")
    except RuntimeError as e:
        set_state(status="error", message=str(e))
    except Exception as e:
        set_state(status="error", message=f"Something went wrong: {e}")
        raise


# ── Routes ───────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return send_from_directory(app.static_folder, 'index.html')


@app.route("/start", methods=["POST"])
def start():
    if state["status"] in ("recording", "transcribing", "generating"):
        return jsonify({"error": "Already running"}), 409
    duration = int(request.json.get("duration", 5))
    set_state(status="idle", transcript="", image_url=None, message="Starting…")
    threading.Thread(target=run_pipeline, args=(duration,), daemon=True).start()
    return jsonify({"ok": True})


@app.route("/status")
def status():
    with state_lock:
        return jsonify(dict(state))


@app.route("/image")
def image():
    img_path = os.path.join(tempfile.gettempdir(), "last_image.png")
    if not os.path.exists(img_path):
        # fallback to uploaded image
        img_path = os.path.join(tempfile.gettempdir(), "uploaded_image.jpg")
    if not os.path.exists(img_path):
        return "No image yet", 404
    with open(img_path, "rb") as f:
        data = f.read()
    mimetype = "image/jpeg" if img_path.endswith(".jpg") else "image/png"
    return Response(data, mimetype=mimetype, headers={"Cache-Control": "no-store"})


@app.route("/upload", methods=["POST"])
def upload():
    """Accept a client-resized JPEG image and save it as the starting canvas."""
    if "image" not in request.files:
        return jsonify({"error": "No image file in request"}), 400

    file = request.files["image"]
    if file.filename == "":
        return jsonify({"error": "Empty filename"}), 400

    img_path = os.path.join(tempfile.gettempdir(), "uploaded_image.jpg")
    file.save(img_path)

    with state_lock:
        state["uploaded"] = True
        state["image_url"] = "/image"
        state["status"] = "idle"
        state["message"] = "Image uploaded! Tap the mic to modify it."

    return jsonify({"ok": True, "image_url": "/image"})



@app.route("/reset", methods=["POST"])
def reset():
    """Clear server-side state for a fresh start."""
    with state_lock:
        state["status"] = "idle"
        state["transcript"] = ""
        state["image_url"] = None
        state["message"] = "Ready for a fresh start!"
        state["uploaded"] = False
    # Also remove temp files so img2img doesn't pick them up
    for f in ("last_image.png", "uploaded_image.jpg"):
        p = os.path.join(tempfile.gettempdir(), f)
        if os.path.exists(p):
            try:
                os.unlink(p)
            except OSError:
                pass
    return jsonify({"ok": True})


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 55)
    print("  🎨 Dream Painter — Voice to Image")
    print("=" * 55)
    print(f"  ComfyUI expected at : {COMFYUI_URL}")
    print(f"  Workflow file       : {WORKFLOW_FILE}")
    print(f"  Whisper model       : {WHISPER_MODEL} ({WHISPER_DEVICE}/{WHISPER_COMPUTE})")
    print(f"  Open in browser     : http://127.0.0.1:5199")
    print("=" * 55)
    # Seed a tiny placeholder so LoadImage never errors in ComfyUI
    _ensure_placeholder()
    app.run(host="0.0.0.0", port=5199, debug=False, threaded=True)
