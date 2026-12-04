---
name: editing-room
description: "Non-destructive shot-level video-to-video reshoot studio for existing footage (up to 10+ minutes): split by scene cuts, inspect shot thumbnails, stack layered V2V edits (swap_person, change_angle, change_location, move_camera, relight, inpaint, upscale, reframe), render only touched shots via /v1/videos or local ComfyUI, and reassemble frame-accurately."
---

# Open Editing Room

Turn any existing rendered cut, live-action capture, or multi-minute trailer into a **non-destructive shot-level reshoot workspace** powered by `scripts/editing_room.py` and `ffmpeg`/`ffprobe`. Instead of regenerating an entire film when one shot needs a performer swap, camera angle shift, set replacement, relight, or rig removal, split the footage into frame-accurate shots, stack reversible edit layers on specific shots, render only the touched shots, and reassemble the master seamlessly.

Read [v2v-layer-recipes.md](references/v2v-layer-recipes.md) for concrete prompt templates, ComfyUI `--set` overrides, and the canonical layer-stacking order across all 8 operations.

---

## 1. Supported V2V Operations (`--op`)

| Operation | Default Backend | Purpose | Optional `--ref` / `--workflow` |
| :--- | :--- | :--- | :--- |
| `swap_person` | `api` | Replace actor/character identity & wardrobe while preserving blocking and timing | `--ref` character sheet / plate |
| `change_angle` | `api` | Re-shoot the beat from a new camera angle (over-the-shoulder, low-angle, wide) | Optional `--ref` framing plate |
| `change_location` | `api` | Transplant foreground performance into a new environment or season | `--ref` environment plate |
| `move_camera` | `api` | Add or revise continuous camera motion (slow push-in, orbit, crane) | Optional `--ref` |
| `relight` | `comfy` (or `api`) | Match key-light direction, temperature, and contrast to adjacent cuts | Uses `video_relight.json` on ComfyUI |
| `inpaint` | `comfy` (or `api`) | Remove boom mics, rigs, logos, or stray props across frames | Uses `video_inpaint_remove.json` on ComfyUI |
| `upscale` | `comfy` (or `api`) | Temporal diffusion upscaling to 1080p / 4K with LAB color lock | Uses `seedvr2_upscale.json` on ComfyUI |
| `reframe` | `api` | Re-compose aspect ratio or headroom (e.g. `16:9` -> `9:16`) without cropping action | Optional `--ref` |

---

## 2. Four-Stage Non-Destructive Workflow

### Stage 1 — Split Footage & Inspect Thumbnails (`split`)
Detect scene-change cuts with `ffmpeg`, extract frame-accurate `libx264` CRF 18 + `aac` 48kHz stereo shot clips, capture mid-frame JPEG thumbnails, and generate `edit_session.json`:

```bash
python scripts/editing_room.py split path/to/rough_cut.mp4 \
  --out-dir path/to/edit_session \
  --threshold 0.35 \
  --min-shot-sec 1.5 \
  --max-duration-sec 600
```

- Raise `--max-duration-sec` (default `600`, 10 minutes) for longer masters.
- Tune `--threshold` (`0.25–0.45`) if fast whip-pans split too aggressively or subtle dissolves are missed.
- Inspect `<session_dir>/thumbs/shot_001.jpg`, `shot_002.jpg`, ... and `edit_session.json` to pick exact `shot_id` targets without touching neighboring cuts.

### Stage 2 — Stack Edit Layers (`add-layer`)
Every `add-layer` call appends an immutable layer entry onto `shot["layers"]` in `edit_session.json`. Untouched shots and original `<session_dir>/shots/*.mp4` clips are never overwritten:

```bash
# Example A: Swap performer identity on shot_004 via hosted /v1/videos full-reference
python scripts/editing_room.py add-layer path/to/edit_session/edit_session.json \
  --shot shot_004 \
  --op swap_person \
  --backend api \
  --ref assets/characters/elena_sheet.jpg \
  --prompt "Replace the foreground courier with the woman in <Picture 1> wearing a damp charcoal trench coat, preserving her exact walk timing, head turn, and rain-slicked alley lighting from <Video 1>."

# Example B: Stack a local ComfyUI IC-Light relight pass on top of shot_004
python scripts/editing_room.py add-layer path/to/edit_session/edit_session.json \
  --shot shot_004 \
  --op relight \
  --backend comfy \
  --prompt "warm amber streetlight rim from camera right, cool cyan ambient shadows, natural skin tones"
```

> **Layer Stacking Order:** When combining multiple edits on one shot, stack **geometry/camera first** (`change_angle`, `move_camera`, `reframe`), then **subject/world** (`swap_person`, `change_location`), then **lighting** (`relight`), **cleanup** (`inpaint`), and finally **finishing** (`upscale`).

### Stage 3 — Render Touched Shots Only (`render`)
`render` walks only shots with `>= 1` layer (or a specific subset via `--shots`), chains each layer sequentially (`source_clip` -> `layers/<shot>_L1.mp4` -> `layers/<shot>_L2.mp4`), and routes:
- `backend: "api"` -> builds a temporary MiniMax-H3 `full-reference` manifest (`reference_videos` + optional `reference_images`) and invokes `scripts/render_pipeline.py`.
- `backend: "comfy"` -> maps `relight`, `inpaint`, `upscale` (or an explicit `--workflow <json>`) and invokes `scripts/comfy_runner.py`.

```bash
# Always validate payloads & ComfyUI graphs offline first
python scripts/editing_room.py render path/to/edit_session/edit_session.json --dry-run

# Render only shot_004 (or all pending shots by omitting --shots)
python scripts/editing_room.py render path/to/edit_session/edit_session.json --shots shot_004

# Force re-render a tweaked layer stack
python scripts/editing_room.py render path/to/edit_session/edit_session.json --shots shot_004 --force
```

### Stage 4 — Frame-Accurate Master Reassembly (`reassemble`)
Concatenate every shot in exact original order — picking each shot's latest completed layer if present, otherwise its untouched `source_clip` — normalizing resolution, FPS, pixel format, and 48kHz stereo audio:

```bash
python scripts/editing_room.py reassemble path/to/edit_session/edit_session.json \
  --output path/to/edited_master.mp4 \
  --loudnorm
```

---

## 3. Guardrails & Best Practices

- **Keep source cuts clean:** `split` re-encodes shots at `libx264` CRF 18 with `aac` 48kHz stereo so cuts never suffer keyframe GOP drift during reassembly.
- **Observe legal camera qualifiers on `api` layers:** MiniMax H3 accepts `small` / `large` amplitude and `slow` / `fast` speed only (`medium amplitude` and `medium speed` are invalid and automatically rejected by `validate_manifest.py`).
- **Verify `comfy` nodes before live runs:** Run `python scripts/comfy_runner.py --preflight` before queueing `relight`, `inpaint`, or `upscale` layers against a local ComfyUI server.
- **Preserve audio continuity:** If a `relight` or `api` V2V pass alters ambient sound on a dialogue-heavy cut, demux the original shot's clean audio from `<session_dir>/shots/<shot_id>.mp4` or apply `--loudnorm` on final reassembly.
