@echo off
cd /d G:\workspace\comfy\ComfyUI
call G:\workspace\comfy\.venv\Scripts\activate.bat
python main.py --listen 0.0.0.0 --port 8188 --use-pytorch-cross-attention --disable-pinned-memory
pause
