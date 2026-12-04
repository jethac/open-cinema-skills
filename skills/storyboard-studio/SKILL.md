---
name: storyboard-studio
description: "Pre-visualization Storyboard Studio: scaffold production manifests from scripts, map the 8-spoke Emotion Wheel and Virtual Camera/Lens Optics onto shots, and build printable HTML/PDF visual beat boards."
---

# Storyboard Studio

Turn a plain-text script, beat sheet, or `manifest.json` into a director-ready, **printable HTML/PDF Storyboard Studio Board** with an 8-spoke **Emotion Wheel**, **Virtual Camera & Lens Optics** strip, act/category filters, and continuity asset tracking.

Read [emotion-wheel-and-optics.md](references/emotion-wheel-and-optics.md) for the complete Emotion Wheel blocking/lighting/sound table and Virtual Optics lookup reference.

---

## 1. Workflow: Script -> Manifest -> Visual Beat Board

### Step A: Scaffold from a plain-text script (optional)
If you are starting from a rough beat sheet or screenplay notes rather than an existing `manifest.json`, use `scripts/build_storyboard.py --init-script`:

```bash
python scripts/build_storyboard.py \
  --init-script path/to/beats.txt \
  --out-manifest path/to/manifest.json \
  --output path/to/storyboard.html
```

Supported plain-text line formats in `beats.txt` (blank lines and `#` comments ignored):
- `ACT 1: Title` — sets the current Act number for subsequent beats
- `[gameplay 12s] Title | Prompt or beat description` — creates a `gameplay` shot
- `[cinematic 8s] Title | Prompt or beat description` — creates a `cinematic` shot
- `[title 4s] HEADLINE | Subtitle` — creates a `title_card` shot
- Plain line `Title | Description` — defaults to an `8s` `cinematic` shot

### Step B: Enrich shots with Emotion & Virtual Optics (optional)
`manifest.json` shots can carry optional `emotion` and `optics` metadata (ignored cleanly by `validate_manifest.py`):

```json
{
  "id": "s01",
  "act": 1,
  "title": "6:00 AM Rain Dawn on the Porch",
  "category": "cinematic",
  "duration_sec": 10,
  "emotion": { "primary": "Melancholy", "intensity": 2 },
  "optics": {
    "camera": "35mm Film",
    "lens": "50mm",
    "aperture": "f/2.0",
    "move": "Dolly Push-In",
    "tempo": "Slow Burn"
  }
}
```

When `emotion` or `optics` are omitted, `build_storyboard.py` automatically infers them from the shot's `category`, `prompt`, `title`, and `hud` fields so existing manifests render with full badges out of the box.

### Step C: Build the Printable Storyboard HTML
```bash
python scripts/build_storyboard.py \
  --manifest path/to/manifest.json \
  --output path/to/storyboard.html
```

Key options:
- `--embed-images` — base64-encodes local plate/thumbnail images directly into the HTML so the single file can be shared anywhere offline.
- `--columns 3` — sets desktop grid columns (`2`, `3`, or `4`, default `3`).
- `--title "Custom Title"` — overrides the board header title.

---

## 2. What the Generated Storyboard Includes

1. **Executive Summary Header:** Project title, total runtime, shot count, gameplay vs. cinematic ratio bar (with target threshold indicator), and per-Act breakdown pills.
2. **Interactive Filter & Print Toolbar:** Filter live by `All`, `Gameplay`, `Cinematic`, `Title Cards`, or individual `Act N` tabs, plus a **Print / Save PDF** button (`@media print` CSS cleanly formats cards with `break-inside: avoid` and hides interactive chrome).
3. **Per-Shot Storyboard Card:**
   - **16:9 Plate / Frame Thumbnail** (resolved from `first_frame`, `reference_images[0]`, or rendered as a styled title-card/placeholder slate when no image exists).
   - **Emotion Wheel SVG Micro-Badge** (8-spoke radial indicator highlighting the active emotion spoke + intensity ring `1–3`).
   - **Virtual Optics Strip** (Camera body, focal length, aperture $f$-stop, camera move preset, and tempo).
   - **Continuity & HUD Chips** (Mode badge, referenced asset keys, and simulated gameplay HUD summary when present).
   - **Action & Dialogue Preview** (Cleaned `[Shot N]` beat summary plus highlighted `<d>` dialogue lines).
