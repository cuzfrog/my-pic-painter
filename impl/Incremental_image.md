# Plan: Incremental Image Building for Dream Painter

## Goal
Enable a conversational image generation experience where children can modify a previously generated image by giving further instructions (e.g., "a blue dinosaur" $\rightarrow$ "give him a red hat"), while also providing a way to reset the process.

## Technical Strategy

### 1. Image-to-Image (img2img) Integration
To maintain visual consistency, we will transition from a pure Text-to-Image (txt2img) workflow to an Image-to-Image (img2img) workflow for subsequent requests.

- **Baseline (Reset/New):** `EmptyLatentImage` $\rightarrow$ `KSampler` (denoise = 1.0).
- **Incremental:** `LoadImage` (last generated image) $\rightarrow$ `VAEEncode` $\rightarrow$ `KSampler` (denoise = 0.5 to 0.7).

### 2. Prompt Management
Since the app currently uses raw transcriptions, we need a way to handle incremental instructions.
- **Simple Approach:** Maintain a `current_prompt` string in `app.py`. Append new transcriptions to the existing prompt.
- **Advanced Approach (Optional):** Integrate a lightweight LLM to merge the previous prompt and new instruction into a coherent new prompt.
- **Initial implementation:** We will start with prompt concatenation/replacement and rely on the img2img latent for visual continuity.

### 3. ComfyUI Workflow Changes (`workflow_api.json`)
The workflow needs to be expanded to include the img2img path:
- Add a **`LoadImage`** node to load the previous output.
- Add a **`VAEEncode`** node to convert that image into latent space.
- The `KSampler` node's `latent_image` input will be dynamically pointed to either the `EmptyLatentImage` node or the `VAEEncode` node depending on whether we are in "incremental" or "reset" mode.

### 4. State Management in `app.py`
The Flask application will maintain the following state:
- `last_image_path`: Path to the most recently generated image in the ComfyUI output folder.
- `current_prompt`: The accumulated text description.
- `is_incremental`: A boolean flag indicating if the next generation should be based on the previous image.

## Image Upload (Custom Starting Canvas)

### Rationale
Users can upload their own image as the starting canvas instead of generating from scratch. The uploaded image becomes the base for incremental voice modifications via img2img.

### Client-Side Resizing
- After file selection, the browser resizes the image to **max 1024 px on the longest side** using a `<canvas>`, preserving aspect ratio.
- This reduces upload bandwidth and ensures a consistent input size for ComfyUI.
- The resized image is sent to the server as a JPEG blob via `POST /upload`.

### Server-Side (`app.py`)
- `POST /upload` accepts the image blob, saves it to disk (temp dir), and records the path in `state["uploaded_image_path"]`.
- When an uploaded image exists, `submit_to_comfyui()` injects it into the `LoadImage` node of the workflow so ComfyUI uses it as the img2img source.
- The output image respects the aspect ratio of the uploaded input (denoising preserves structure).

### UI (`index.html`)
- An 📷 upload button sits alongside the 🎤 record button in the bottom bar.
- The image frame is no longer forced to a 1:1 square; it fills available space and the image uses `object-fit: contain` to preserve any aspect ratio.
- After upload, the resized preview appears immediately in the frame.

## Implementation Steps

### Step 1: Update `workflow_api.json`
Modify the API JSON to include the `LoadImage` and `VAEEncode` nodes. Ensure the `KSampler` is configured to accept inputs from both paths.

### Step 2: Enhance `app.py` Logic
- **State Tracking:** Add variables to track the last image and the current prompt.
- **Dynamic JSON Injection:** Before sending the prompt to ComfyUI, `app.py` will:
    - If `is_incremental` is True:
        - Set `KSampler`'s `latent_image` input to the `VAEEncode` node.
        - Update `LoadImage` node with the `last_image_path`.
        - Set `KSampler`'s `denoise` value to $\approx 0.6$.
    - If `is_incremental` is False (or Reset):
        - Set `KSampler`'s `latent_image` input to the `EmptyLatentImage` node.
        - Set `KSampler`'s `denoise` value to $1.0$.
- **Prompt Merging:** Implement a simple logic to combine the new transcription with the previous prompt.

### Step 3: UI Updates
- Add a **"Reset Canvas"** button to the browser interface.
- When clicked, it sends a request to `/reset`, which sets `is_incremental = False` and clears `current_prompt`.

### Step 4: Voice Trigger for Reset (Bonus)
Implement keyword detection in the transcript (e.g., "start over", "clear", "new picture") to automatically trigger a reset.

## Success Criteria
- First request generates a new image from scratch.
- Second request modifies the first image (visual elements persist) rather than creating a completely new scene.
- "Reset" button/command successfully returns the app to the baseline txt2img state.
