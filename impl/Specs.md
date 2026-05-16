# ComfyUI Setup Guide — AMD Radeon RX 9060 XT on Windows 11
> **Target:** AI agent execution via Windows CMD  
> **GPU:** AMD Radeon RX 9060 XT 16GB (RDNA 4, gfx1201)  
> **ROCm:** 7.2.x (latest production as of May 2026)  
> **AMD Driver:** 26.3.1 ✅  
> **Smart App Control:** OFF ✅  
> **Install root:** `G:\workspace\comfy`  
> **Venv location:** `G:\workspace\comfy\.venv`  
> **Shell:** Windows Command Prompt (cmd.exe)

---

## ⚠️ Critical: Python 3.12 Required

AMD's Windows ROCm PyTorch wheels are **only published for Python 3.12** (`cp312`).  
Your system Python is 3.13, which has **no matching wheels** and will fail at install time.

**The agent must check for Python 3.12 before proceeding:**

```cmd
py -3.12 --version
```

**Expected output:** `Python 3.12.x`

**If this fails** (Python 3.12 not found), download and install it from:
> https://www.python.org/downloads/release/python-31210/

Install it with **"Add Python to PATH" unchecked** — you only need it available via the `py` launcher. Your system Python 3.13 remains the default and is untouched.

**Do not proceed past this point until `py -3.12 --version` succeeds.**

---

## Step 1 — Create the Install Directory

```cmd
mkdir G:\workspace\comfy
cd G:\workspace\comfy
```

---

## Step 2 — Create a Python 3.12 Virtual Environment

Explicitly target Python 3.12 via the `py` launcher:

```cmd
py -3.12 -m venv G:\workspace\comfy\.venv
```

Activate it:

```cmd
G:\workspace\comfy\.venv\Scripts\activate.bat
```

**Expected:** Prompt prefix changes to `(.venv)`.

Verify the venv is running 3.12:

```cmd
python --version
```

**Expected output:** `Python 3.12.x`

> If it prints `3.13.x`, the wrong Python was used. Delete `.venv` and redo:
> ```cmd
> rmdir /s /q G:\workspace\comfy\.venv
> py -3.12 -m venv G:\workspace\comfy\.venv
> G:\workspace\comfy\.venv\Scripts\activate.bat
> ```

---

## Step 3 — Upgrade pip

```cmd
python -m pip install --upgrade pip
```

---

## Step 4 — Install ROCm SDK (Windows runtime)

AMD distributes the Windows ROCm runtime as pip wheels from `repo.radeon.com`.  
Install the ROCm 7.2.1 SDK components (the latest Windows-published build under the 7.2.x line):

```cmd
pip install --no-cache-dir ^
    https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/rocm_sdk_core-7.2.1-py3-none-win_amd64.whl ^
    https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/rocm_sdk_devel-7.2.1-py3-none-win_amd64.whl ^
    https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/rocm_sdk_libraries_custom-7.2.1-py3-none-win_amd64.whl
```

> **Note:** Large download (~3 GB). May take several minutes.  
> If any URL returns 404, browse https://repo.radeon.com/rocm/windows/ to find the current folder name and update accordingly.

---

## Step 5 — Install ROCm PyTorch Wheels

```cmd
pip install --no-cache-dir ^
    https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/torch-2.9.1+rocm7.2.1-cp312-cp312-win_amd64.whl ^
    https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/torchaudio-2.9.1+rocm7.2.1-cp312-cp312-win_amd64.whl ^
    https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/torchvision-0.24.1+rocm7.2.1-cp312-cp312-win_amd64.whl
```

> **Note:** Another large download (~700 MB). May take several minutes.

---

## Step 6 — Verify GPU Detection (Hard Gate)

Do not proceed until all three checks pass.

**1. Check import works:**
```cmd
python -c "import torch" 2>nul && echo SUCCESS || echo FAILURE
```
**Expected:** `SUCCESS`

**2. Check GPU is visible:**
```cmd
python -c "import torch; print(torch.cuda.is_available())"
```
**Expected:** `True`

**3. Check GPU name:**
```cmd
python -c "import torch; print(torch.cuda.get_device_name(0))"
```
**Expected:** `AMD Radeon RX 9060 XT`

**4. Check ROCm version in use:**
```cmd
python -c "import torch; print(torch.__version__)"
```
**Expected:** `2.9.1+rocm7.2.1`

> **If `cuda.is_available()` returns `False`:**
> - Reboot Windows and retry — ROCm driver state can persist across installs
> - Re-check that Smart App Control is OFF (Windows Security → App & browser control)
> - Re-install the ROCm SDK wheels from Step 4 with `pip install --force-reinstall`

---

## Step 7 — Clone ComfyUI

```cmd
cd G:\workspace\comfy
git clone https://github.com/comfyanonymous/ComfyUI.git
```

This creates `G:\workspace\comfy\ComfyUI\`.

---

## Step 8 — Install ComfyUI Dependencies

```cmd
cd G:\workspace\comfy\ComfyUI
pip install -r requirements.txt
```

---

## Step 9 — Launch ComfyUI

### Local access only (this machine):
```cmd
cd G:\workspace\comfy\ComfyUI
python main.py --use-pytorch-cross-attention --disable-pinned-memory
```

### LAN access (accessible from other PCs on the network):
```cmd
cd G:\workspace\comfy\ComfyUI
python main.py --listen 0.0.0.0 --port 8188 --use-pytorch-cross-attention --disable-pinned-memory
```

**Expected terminal output:**
```
** ComfyUI startup time: ...
** Platform: Windows
** Python version: 3.12.x
...
To see the GUI go to: http://0.0.0.0:8188
```

Open a browser and navigate to:
- **Same PC:** `http://127.0.0.1:8188`
- **Other PC on LAN:** `http://<this-PC-LAN-IP>:8188`

To find this PC's LAN IP:
```cmd
ipconfig
```
Look for `IPv4 Address` under your active network adapter.

---

## Step 10 — Launch Flag Reference

| Flag | Purpose |
|---|---|
| `--use-pytorch-cross-attention` | Required for ROCm on Windows; avoids Flash Attention errors |
| `--disable-pinned-memory` | Reduces OOM crash risk on AMD Windows |
| `--listen 0.0.0.0` | Allow LAN access from other devices |
| `--port 8188` | Default port; change if already in use |
| `--lowvram` | Only add if hitting VRAM errors (unlikely with 16 GB) |

---

## Step 11 — Create a Reusable Launch Script

Save as `G:\workspace\comfy\start.bat`:

```bat
@echo off
cd /d G:\workspace\comfy\ComfyUI
call G:\workspace\comfy\.venv\Scripts\activate.bat
python main.py --listen 0.0.0.0 --port 8188 --use-pytorch-cross-attention --disable-pinned-memory
pause
```

Run anytime with:
```cmd
G:\workspace\comfy\start.bat
```

---

## Troubleshooting

### Wheel URL 404 errors
AMD's published Windows folder as of May 2026 is `rocm-rel-7.2.1`. If a URL returns 404, browse:
> https://repo.radeon.com/rocm/windows/

Find the latest folder, then reconstruct the wheel URLs using the same filename pattern (e.g. replace `7.2.1` with the newer version string).

### `python --version` shows 3.13 after venv activation
The venv was built with 3.13. Rebuild it:
```cmd
rmdir /s /q G:\workspace\comfy\.venv
py -3.12 -m venv G:\workspace\comfy\.venv
G:\workspace\comfy\.venv\Scripts\activate.bat
```

### Port 8188 already in use
```cmd
python main.py --listen 0.0.0.0 --port 8189 --use-pytorch-cross-attention --disable-pinned-memory
```

### ComfyUI Manager not present
```cmd
cd G:\workspace\comfy\ComfyUI\custom_nodes
git clone https://github.com/ltdrdata/ComfyUI-Manager.git
```
Restart ComfyUI after cloning.

### Out of memory during generation
Add `--lowvram` to the launch command. With 16 GB VRAM this should be rare.

---

## Directory Structure

```
G:\workspace\comfy\
├── .venv\                         ← Python 3.12 virtual environment (ROCm wheels)
├── start.bat                      ← Reusable launch script
└── ComfyUI\                       ← Cloned repo
    ├── main.py
    ├── models\
    │   ├── checkpoints\           ← Put .safetensors model files here
    │   ├── loras\
    │   ├── vae\
    │   └── ...
    ├── custom_nodes\              ← Extensions go here
    └── output\                    ← Generated images saved here
```

---

## Key References

| Resource | URL |
|---|---|
| ComfyUI GitHub | https://github.com/comfyanonymous/ComfyUI |
| AMD ROCm Windows wheels index | https://repo.radeon.com/rocm/windows/ |
| AMD ROCm Windows install guide | https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/install/installrad/windows/howto_windows.html |
| Python 3.12 download | https://www.python.org/downloads/release/python-31210/ |
| ComfyUI Manager | https://github.com/ltdrdata/ComfyUI-Manager |
| Hugging Face models | https://huggingface.co/models?pipeline_tag=text-to-image |