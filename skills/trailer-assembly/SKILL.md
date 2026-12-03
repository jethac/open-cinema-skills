---
name: trailer-assembly
description: "Validate production manifests, run resumable batch video generation against any OpenAI-compatible /v1/videos endpoint, composite optional simulated-gameplay HUDs and title cards, and master final MP4 cuts + QC contact sheets with ffmpeg."
---

# Trailer Assembly

Execute and verify multi-minute AI video productions deterministically with local stdlib-only Python and `ffmpeg`.

Read [manifest-schema.md](references/manifest-schema.md) for the exact `manifest.json` structure.

## 1. Standard Execution Loop

```bash
# Step 1: Validate manifest math, H3 invariants, and file anchors
python scripts/validate_manifest.py <path/to/manifest.json>

# Step 2: Dry-run payload inspection (zero network calls)
python scripts/render_pipeline.py <path/to/manifest.json> --dry-run

# Step 3: Pilot-render 2-3 anchor shots first to verify look & camera lock
python scripts/render_pipeline.py <path/to/manifest.json> --shots s01,s02,s06

# Step 4: Render full manifest (resumable; skips existing verified clips)
python scripts/render_pipeline.py <path/to/manifest.json>

# Step 5: Assemble final master MP4 + contact sheet QC
python scripts/assemble_trailer.py <path/to/manifest.json> \
  --output <path/to/master.mp4> \
  --contact-sheet
```

## 2. Deterministic Post-Processing (`assemble_trailer.py`)

- **Video normalization:** Uniform resolution (default `1280x720` or `1920x1080`), `24` or `30` FPS, `yuv420p`, `libx264` CRF 18.
- **Simulated-Gameplay HUD Overlay:** When a shot has `category: "gameplay"` and a `hud` block (clock, location, clean/off-book cash, stamina/ammo/status pill), `assemble_trailer.py` renders a crisp, minimal game HUD via `ffmpeg` `drawbox`/`drawtext` directly onto the gameplay clip — keeping typography 100% legible and automatically omitting it on `cinematic` shots.
- **Title & Chapter Cards:** Shots with `category: "title_card"` are generated locally in `ffmpeg` (zero video-model text garbling, exact font/timing/fade control).
- **Audio Continuity:** Normalizes every clip to stereo `48 kHz` and applies EBU R128 loudness normalization (`loudnorm=I=-16:TP=-1.5:LRA=11`) with smooth clip fades so cuts never pop.
- **Contact Sheet QC:** Automatically extracts the mid-frame of every clip, labels it with `shot_id`, `category`, and duration, and tiles all shots into a single `contact-sheet.jpg` for rapid visual inspection.
