---
name: keyframe-stills
description: "Generate clean, continuity-locked hero keyframe stills (environment establishing plates, isometric gameplay plates, and 35mm cutscene plates) to bridge the gap from idea to I2VA/FL2VA video rendering."
---

# Keyframe Stills

Video models drift least when they animate from an approved **hero still** (`I2VA` or `FL2VA`) rather than hallucinating composition, lighting, and character proportions from text alone (`T2VA`). This skill covers the **Idea → Hero-Frame Still → Animate** workflow.

Read [in-scene-plates.md](references/in-scene-plates.md) for why in-scene hero plates outperform studio portrait lineups and for concrete prompt recipes across establishing, isometric gameplay, and 35mm cutscene plates.

## 1. The Idea → Hero-Frame Still → Animate Workflow

1. **Lock the Plate Before Spending Video Credits:**
   - Generate 1–3 candidate still frames per key beat using `scripts/generate_stills.py`.
   - Visually inspect composition, silhouette readability, lighting direction, prop placement, and wardrobe continuity *before* calling `/v1/videos`.
   - Iterating on a still costs a fraction of a video render and eliminates wasted video generations caused by bad framing or off-model characters.
2. **Strip Metadata & Normalize to Baseline JPEG:**
   - Many image generators embed large ICC color profiles, XMP blocks, or EXIF chunks (or emit PNG/WebP/progressive JPEG) that cause strict video APIs to reject `first_frame` uploads.
   - `scripts/generate_stills.py` automatically strips all metadata (`-map_metadata -1`) and transcodes every output via `ffmpeg` into a clean **baseline JPEG** (`SOF0` marker near the start of the file, `yuvj420p`, even dimensions).
3. **Feed Approved Stills into the Video Pipeline:**
   - Reference approved stills in `manifest.json` under `assets.environments`, `assets.characters`, or per-shot `first_frame` / `last_frame`.
   - Use `I2VA` when animating a single hero plate forward in time, or `FL2VA` when bridging two approved keyframe stills (e.g., wide establishing plate → close-up reaction plate).

## 2. Generating Stills with `scripts/generate_stills.py`

Configure any OpenAI-compatible `/v1/images/generations` endpoint via environment variables (or `.env`):

```bash
export IMAGE_API_BASE_URL="https://your-provider.example/v1"
export IMAGE_API_KEY="sk-..."
export IMAGE_MODEL="your-image-model"
```

### Single-Prompt Mode
```bash
# Preview payload without network calls
python scripts/generate_stills.py \
  --prompt "Elevated 3/4 isometric gameplay plate of a rain-slicked timbermill courtyard at dusk..." \
  --output assets/plates/courtyard_iso.jpg \
  --size 1920x1080 \
  --dry-run

# Generate and normalize to baseline JPEG
python scripts/generate_stills.py \
  --prompt "Elevated 3/4 isometric gameplay plate of a rain-slicked timbermill courtyard at dusk..." \
  --output assets/plates/courtyard_iso.jpg \
  --size 1920x1080
```

### Batch Manifest Mode
Create a JSON manifest (`stills.json`):
```json
{
  "stills": [
    {
      "id": "env_farmstead_dusk",
      "prompt": "Wide 35mm establishing plate of a weathered cedar farmstead...",
      "output": "assets/plates/farmstead_dusk.jpg",
      "size": "1920x1080"
    },
    {
      "id": "gp_courtyard_iso",
      "prompt": "Elevated 3/4 isometric gameplay plate...",
      "output": "assets/plates/courtyard_iso.jpg",
      "size": "1920x1080"
    }
  ]
}
```
Run in batch (already-existing files are skipped unless `--overwrite` is passed):
```bash
python scripts/generate_stills.py --stills-manifest stills.json --dry-run
python scripts/generate_stills.py --stills-manifest stills.json
```

## 3. Still-to-Video Handoff Checklist

- **No baked UI or text on `I2VA`/`FL2VA` source plates:** Keep raw keyframe stills completely clean of HUDs, watermarks, or title typography. (Use `--bake-title` only when emitting a separate `_cover.jpg` thumbnail/key-art variant.)
- **Match aspect ratio to the target video:** Generate `16:9` (`1920x1080` or `1792x1024`) for widescreen trailers and `9:16` (`1080x1920`) for vertical shorts so `I2VA` never crops awkwardly.
- **Leave motion headroom:** Frame subjects with directional lead room (e.g., space ahead of a walking character or swinging tool) so the video model has room to animate naturally.
- **Check baseline JPEG health:** Verify with `ffprobe` or `generate_stills.py` output that every plate is a clean baseline JPEG with zero oversized metadata headers.
