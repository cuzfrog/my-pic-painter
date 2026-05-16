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
import tempfile
import threading
import time
import uuid
import wave

import numpy as np
import requests
import sounddevice as sd
from faster_whisper import WhisperModel
from flask import Flask, Response, jsonify, render_template_string, request
from scipy.io import wavfile

# ── Configuration ────────────────────────────────────────────────────────────

COMFYUI_URL      = "http://127.0.0.1:8188"
WHISPER_MODEL    = "small"        # tiny | base | small | medium | large-v3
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


def submit_to_comfyui(prompt_text):
    """Inject prompt into workflow and POST to ComfyUI. Returns image bytes."""
    workflow = load_workflow()

    # Inject positive prompt
    pos_id = find_node_by_title(workflow, "positive")
    if pos_id:
        workflow[pos_id]["inputs"]["text"] = prompt_text
    else:
        # Fallback: find first CLIPTextEncode node
        for node_id, node in workflow.items():
            if node.get("class_type") == "CLIPTextEncode":
                workflow[node_id]["inputs"]["text"] = prompt_text
                break

    # Inject negative prompt
    neg_id = find_node_by_title(workflow, "negative")
    if neg_id:
        workflow[neg_id]["inputs"]["text"] = NEGATIVE_PROMPT

    # Randomise seed to avoid cached results
    for node in workflow.values():
        if node.get("class_type") == "KSampler":
            node["inputs"]["seed"] = random.randint(0, 2**32 - 1)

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
            for node_out in outputs.values():
                for img in node_out.get("images", []):
                    params = {"filename": img["filename"], "subfolder": img.get("subfolder", ""), "type": img["type"]}
                    img_resp = requests.get(f"{COMFYUI_URL}/view", params=params, timeout=30)
                    img_resp.raise_for_status()
                    return img_resp.content
            break  # outputs exist but no images — something went wrong

    raise RuntimeError("ComfyUI did not return an image within the timeout.")


def record_audio(duration=MAX_RECORD_SECS):
    """Record from default mic, return WAV bytes."""
    set_state(status="recording", message=f"Listening… (up to {duration}s)")
    frames = sd.rec(int(duration * SAMPLE_RATE), samplerate=SAMPLE_RATE, channels=1, dtype="float32")
    sd.wait()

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
        img_path = os.path.join(os.path.dirname(__file__), "last_image.png")
        with open(img_path, "wb") as f:
            f.write(image_bytes)

        set_state(status="done", image_url="/image", message=f'Here it is! "{transcript}"')

    except FileNotFoundError as e:
        set_state(status="error", message=f"Setup needed: {e}")
    except requests.exceptions.ConnectionError:
        set_state(status="error", message="Can't reach ComfyUI. Is it running on port 8188?")
    except Exception as e:
        set_state(status="error", message=f"Something went wrong: {e}")
        raise


# ── Routes ───────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template_string(HTML)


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
    img_path = os.path.join(os.path.dirname(__file__), "last_image.png")
    if not os.path.exists(img_path):
        return "No image yet", 404
    with open(img_path, "rb") as f:
        data = f.read()
    # Cache-busting via unique etag
    return Response(data, mimetype="image/png", headers={"Cache-Control": "no-store"})


# ── HTML (single-file UI) ─────────────────────────────────────────────────────

HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>🎨 Dream Painter</title>
<link href="https://fonts.googleapis.com/css2?family=Fredoka+One&family=Nunito:wght@400;600;800&display=swap" rel="stylesheet">
<style>
  :root {
    --sky:    #e8f4ff;
    --cloud:  #ffffff;
    --sun:    #ffcc00;
    --grass:  #5bc95b;
    --pop1:   #ff6b6b;
    --pop2:   #845ec2;
    --pop3:   #00c2a8;
    --ink:    #1a1a2e;
    --muted:  #6b7a99;
    --radius: 24px;
  }

  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

  body {
    font-family: 'Nunito', sans-serif;
    background: var(--sky);
    min-height: 100vh;
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 24px 16px 48px;
    overflow-x: hidden;
  }

  /* Floating bubbles background */
  body::before {
    content: '';
    position: fixed; inset: 0;
    background:
      radial-gradient(circle at 15% 20%, #ffd6e0 0%, transparent 35%),
      radial-gradient(circle at 85% 10%, #d6e8ff 0%, transparent 30%),
      radial-gradient(circle at 50% 80%, #d6ffe8 0%, transparent 40%);
    pointer-events: none; z-index: 0;
  }

  .wrap { position: relative; z-index: 1; width: 100%; max-width: 680px; }

  /* Header */
  .header {
    text-align: center;
    margin-bottom: 32px;
  }
  .header h1 {
    font-family: 'Fredoka One', cursive;
    font-size: clamp(2.4rem, 7vw, 3.6rem);
    color: var(--pop2);
    line-height: 1.1;
    text-shadow: 3px 3px 0 #e0d0ff;
    letter-spacing: 0.5px;
  }
  .header p {
    font-size: 1.1rem;
    color: var(--muted);
    font-weight: 600;
    margin-top: 6px;
  }

  /* Duration picker */
  .duration-row {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
    margin-bottom: 28px;
    flex-wrap: wrap;
  }
  .duration-row label {
    font-weight: 800;
    color: var(--ink);
    font-size: 1rem;
  }
  .dur-btn {
    background: white;
    border: 3px solid #d0d8f0;
    border-radius: 50px;
    padding: 6px 18px;
    font-family: 'Nunito', sans-serif;
    font-size: 0.95rem;
    font-weight: 800;
    color: var(--muted);
    cursor: pointer;
    transition: all 0.15s;
  }
  .dur-btn:hover { border-color: var(--pop2); color: var(--pop2); }
  .dur-btn.active {
    background: var(--pop2);
    border-color: var(--pop2);
    color: white;
    transform: scale(1.08);
  }

  /* Big record button */
  .record-area {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 16px;
    margin-bottom: 32px;
  }

  #recordBtn {
    width: 180px; height: 180px;
    border-radius: 50%;
    background: linear-gradient(135deg, var(--pop1) 0%, #ff8e8e 100%);
    border: none;
    cursor: pointer;
    box-shadow: 0 8px 32px rgba(255,107,107,0.4), 0 0 0 0 rgba(255,107,107,0.3);
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 8px;
    transition: transform 0.15s, box-shadow 0.15s;
    position: relative;
  }
  #recordBtn:hover { transform: scale(1.06); }
  #recordBtn:active { transform: scale(0.96); }
  #recordBtn.recording {
    background: linear-gradient(135deg, #ff3c3c 0%, #ff6b6b 100%);
    animation: pulse 1s ease-in-out infinite;
  }
  #recordBtn.working {
    background: linear-gradient(135deg, var(--pop3) 0%, #00e0c8 100%);
    box-shadow: 0 8px 32px rgba(0,194,168,0.4);
    cursor: not-allowed;
    animation: spin-glow 2s linear infinite;
  }
  #recordBtn.done-state {
    background: linear-gradient(135deg, var(--grass) 0%, #7de87d 100%);
    box-shadow: 0 8px 32px rgba(91,201,91,0.4);
  }

  @keyframes pulse {
    0%, 100% { box-shadow: 0 8px 32px rgba(255,60,60,0.4), 0 0 0 0 rgba(255,60,60,0.3); }
    50% { box-shadow: 0 8px 32px rgba(255,60,60,0.6), 0 0 0 24px rgba(255,60,60,0); }
  }
  @keyframes spin-glow {
    0%, 100% { box-shadow: 0 8px 32px rgba(0,194,168,0.6); }
    50% { box-shadow: 0 8px 48px rgba(0,194,168,0.9); }
  }

  .btn-icon { font-size: 3rem; line-height: 1; }
  .btn-label {
    font-family: 'Fredoka One', cursive;
    font-size: 1.1rem;
    color: white;
    text-shadow: 0 2px 4px rgba(0,0,0,0.2);
    letter-spacing: 0.5px;
  }

  /* Progress bar */
  .progress-wrap {
    width: 180px;
    height: 10px;
    background: #dde4f5;
    border-radius: 10px;
    overflow: hidden;
    display: none;
  }
  .progress-wrap.visible { display: block; }
  .progress-bar {
    height: 100%;
    background: linear-gradient(90deg, var(--pop2), var(--pop1));
    width: 0%;
    border-radius: 10px;
    transition: width 0.1s linear;
  }

  /* Status message */
  #statusMsg {
    font-size: 1.1rem;
    font-weight: 700;
    color: var(--ink);
    text-align: center;
    min-height: 1.5em;
    transition: opacity 0.3s;
  }
  #statusMsg.dim { opacity: 0.5; }

  /* Transcript bubble */
  #transcriptBubble {
    background: white;
    border-radius: 20px;
    border: 3px solid #e8eaf8;
    padding: 16px 20px;
    font-size: 1.05rem;
    font-weight: 600;
    color: var(--pop2);
    text-align: center;
    display: none;
    margin-bottom: 24px;
    box-shadow: 0 4px 20px rgba(132,94,194,0.1);
    animation: pop-in 0.3s cubic-bezier(0.34,1.56,0.64,1);
  }
  #transcriptBubble.visible { display: block; }
  @keyframes pop-in {
    from { opacity: 0; transform: scale(0.85); }
    to   { opacity: 1; transform: scale(1); }
  }

  /* Image display */
  .image-frame {
    width: 100%;
    background: white;
    border-radius: var(--radius);
    border: 4px solid #e8eaf8;
    overflow: hidden;
    box-shadow: 0 12px 40px rgba(0,0,0,0.08);
    display: none;
    animation: pop-in 0.4s cubic-bezier(0.34,1.56,0.64,1);
  }
  .image-frame.visible { display: block; }
  .image-frame img {
    width: 100%;
    height: auto;
    display: block;
  }

  /* Spinner overlay inside button while working */
  .spinner {
    position: absolute;
    width: 60px; height: 60px;
    border: 5px solid rgba(255,255,255,0.3);
    border-top-color: white;
    border-radius: 50%;
    animation: rot 0.8s linear infinite;
    display: none;
  }
  #recordBtn.working .spinner { display: block; }
  #recordBtn.working .btn-icon,
  #recordBtn.working .btn-label { display: none; }
  @keyframes rot { to { transform: rotate(360deg); } }

  /* Error state */
  .error-box {
    background: #fff0f0;
    border: 3px solid var(--pop1);
    border-radius: 16px;
    padding: 14px 18px;
    color: #c0392b;
    font-weight: 700;
    text-align: center;
    display: none;
    margin-top: 16px;
    animation: pop-in 0.3s ease;
  }
  .error-box.visible { display: block; }

  /* Footer hint */
  .hint {
    margin-top: 24px;
    text-align: center;
    font-size: 0.85rem;
    color: var(--muted);
    font-weight: 600;
  }
</style>
</head>
<body>
<div class="wrap">

  <header class="header">
    <h1>🎨 Dream Painter</h1>
    <p>Say what you want to see, and watch it appear!</p>
  </header>

  <!-- Duration chooser -->
  <div class="duration-row">
    <label>⏱ How long to listen?</label>
    <button class="dur-btn" data-s="3">3s</button>
    <button class="dur-btn active" data-s="5">5s</button>
    <button class="dur-btn" data-s="8">8s</button>
    <button class="dur-btn" data-s="10">10s</button>
  </div>

  <!-- Record button area -->
  <div class="record-area">
    <button id="recordBtn" onclick="startPipeline()">
      <div class="spinner"></div>
      <span class="btn-icon">🎤</span>
      <span class="btn-label">Tap &amp; Talk!</span>
    </button>
    <div class="progress-wrap" id="progressWrap">
      <div class="progress-bar" id="progressBar"></div>
    </div>
    <div id="statusMsg" class="dim">Ready — tap the button and describe your picture!</div>
  </div>

  <!-- What was heard -->
  <div id="transcriptBubble"></div>

  <!-- Error box -->
  <div class="error-box" id="errorBox"></div>

  <!-- Generated image -->
  <div class="image-frame" id="imageFrame">
    <img id="outputImg" src="" alt="Generated image">
  </div>

  <p class="hint">🌟 Try: "a purple dragon flying over a rainbow castle" or "a cat astronaut on the moon"</p>

</div>

<script>
let duration = 5;
let pollTimer = null;
let progressTimer = null;
let progressStart = null;

// Duration buttons
document.querySelectorAll('.dur-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.dur-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    duration = parseInt(btn.dataset.s);
  });
});

function setBtn(mode) {
  const btn = document.getElementById('recordBtn');
  btn.className = '';
  if (mode === 'recording') btn.classList.add('recording');
  else if (mode === 'working') btn.classList.add('working');
  else if (mode === 'done') btn.classList.add('done-state');
}

function showProgress(secs) {
  const wrap = document.getElementById('progressWrap');
  const bar  = document.getElementById('progressBar');
  wrap.classList.add('visible');
  bar.style.width = '0%';
  progressStart = Date.now();
  clearInterval(progressTimer);
  progressTimer = setInterval(() => {
    const pct = Math.min(100, ((Date.now() - progressStart) / (secs * 1000)) * 100);
    bar.style.width = pct + '%';
    if (pct >= 100) { clearInterval(progressTimer); }
  }, 50);
}

function hideProgress() {
  clearInterval(progressTimer);
  document.getElementById('progressWrap').classList.remove('visible');
  document.getElementById('progressBar').style.width = '0%';
}

function setStatus(msg, dim=false) {
  const el = document.getElementById('statusMsg');
  el.textContent = msg;
  el.className = dim ? 'dim' : '';
}

function showTranscript(text) {
  const el = document.getElementById('transcriptBubble');
  el.textContent = '💬 "' + text + '"';
  el.classList.add('visible');
}

function hideTranscript() {
  document.getElementById('transcriptBubble').classList.remove('visible');
}

function showError(msg) {
  const el = document.getElementById('errorBox');
  el.textContent = '⚠️ ' + msg;
  el.classList.add('visible');
}

function hideError() {
  document.getElementById('errorBox').classList.remove('visible');
}

function showImage(url) {
  const frame = document.getElementById('imageFrame');
  const img   = document.getElementById('outputImg');
  img.src = url + '?t=' + Date.now();  // cache bust
  frame.classList.add('visible');
}

async function startPipeline() {
  // Prevent double-click while running
  const s = await (await fetch('/status')).json();
  if (['recording','transcribing','generating'].includes(s.status)) return;

  // Reset UI
  hideError();
  hideTranscript();
  document.getElementById('imageFrame').classList.remove('visible');
  setBtn('recording');
  setStatus('🎤 Listening…');
  showProgress(duration);

  // Kick off backend
  await fetch('/start', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({duration})
  });

  // Poll for updates
  clearInterval(pollTimer);
  pollTimer = setInterval(poll, 600);
}

async function poll() {
  try {
    const s = await (await fetch('/status')).json();
    setStatus(s.message || '');

    if (s.status === 'recording') {
      setBtn('recording');
    } else if (s.status === 'transcribing' || s.status === 'generating') {
      hideProgress();
      setBtn('working');
      if (s.transcript) showTranscript(s.transcript);
    } else if (s.status === 'done') {
      clearInterval(pollTimer);
      hideProgress();
      setBtn('done');
      if (s.transcript) showTranscript(s.transcript);
      if (s.image_url)  showImage(s.image_url);
      setStatus('✨ ' + s.message);
    } else if (s.status === 'error') {
      clearInterval(pollTimer);
      hideProgress();
      setBtn('');
      showError(s.message);
      setStatus('Tap to try again!', true);
    }
  } catch(e) {
    clearInterval(pollTimer);
    showError('Lost connection to the app server.');
  }
}
</script>
</body>
</html>
"""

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
    app.run(host="0.0.0.0", port=5199, debug=False, threaded=True)
