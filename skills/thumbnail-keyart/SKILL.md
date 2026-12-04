---
name: thumbnail-keyart
description: "Create high-impact Steam capsules, YouTube thumbnails (16:9), and vertical video covers (9:16) from rendered hero frames or generated stills with typography-safe composition zones and ffmpeg text-overlay baking."
---

# Thumbnail & Key Art

Turn approved hero stills or extracted video frames into clean, high-contrast **Steam capsules**, **YouTube thumbnails (16:9)**, and **vertical video covers (9:16)** using `ffmpeg` and `scripts/generate_stills.py`.

## 1. Extracting a Hero Frame from a Rendered Video

If your best key-art moment lives inside a rendered trailer or clip, extract a lossless candidate frame first, then bake or crop:

```bash
# Extract frame at 00:04.200 as clean baseline JPEG
ffmpeg -y -ss 00:04.200 -i renders/s03.mp4 -frames:v 1 -map_metadata -1 -c:v mjpeg -q:v 2 -pix_fmt yuvj420p assets/keyart/hero_raw.jpg
```

Keep `hero_raw.jpg` text-free so you can derive multiple aspect ratios and localized title variants from one master plate.

## 2. Target Formats & Typography-Safe Composition Zones

Always compose (or crop) with **negative space** reserved for the title/logo and **platform UI safe zones** kept clear of faces, eyes, and typography.

| Target Format | Dimensions | Aspect | Typography-Safe & UI-Clearance Rules |
|---|---|---|---|
| **YouTube Thumbnail** | `1280x720` or `1920x1080` | `16:9` | Place subject on left or right third; leave opposite third or lower-left open for a 2–4 word title. **Keep bottom-right corner clear** (18% width × 14% height) where YouTube renders the duration badge. |
| **Vertical Video Cover** | `1080x1920` | `9:16` | Keep primary subject face/silhouette in the **center 55%** vertically. Reserve top 20% or upper-middle for title; **keep bottom 25% and right-edge 15% clear** of critical text (covered by platform captions, like/share icons, and progress bars). |
| **Steam Header Capsule** | `920x430` (or `460x215` 1x) | `~2.14:1` | Wide horizontal framing; logo/title sits cleanly on left or center-left over dark/uncluttered sky or shadow, key character/focal prop on right. Must remain readable when scaled down to `231x87` (Small Capsule). |
| **Steam Main Capsule** | `1232x706` (or `616x353` 1x) | `~1.74:1` | Hero key-art composition; strong foreground-background separation, bold high-contrast title silhouette, zero small body text or taglines. |
| **Steam Vertical Capsule** | `748x896` (or `374x448` 1x) | `~0.83:1` | Stack title in upper or lower 25% band with clean sky/vignette behind it; keep character silhouette centered in the middle 50%. |

### Composition Principles for Small-Scale Clickability
- **1–3 focal elements max:** One clear subject + one clear action/prop + readable environment silhouette.
- **Luminance separation:** Rim-light the subject or darken the background zone behind typography so text reads effortlessly at mobile thumbnail size (`~160px` wide).
- **Short, punchy copy:** Title `<= 4` words; optional subtitle `<= 6` words.

## 3. Baking Text Overlays with `ffmpeg` (`drawtext`)

### Critical Escaping Rule
In `ffmpeg` filtergraphs, raw ASCII single quotes (`'`) break `drawtext` quoting. **Always replace ASCII apostrophes (`'`) with the typographic right single quotation mark (`\u2019` / `’`)** before passing strings to `drawtext`, and escape colons (`\:`), backslashes (`\\`), and percent signs (`%%`).

### Using `scripts/generate_stills.py`
When generating a still with `--bake-title` (and optional `--bake-subtitle`), `generate_stills.py` preserves the clean raw still at `--output` and writes a separate `_cover.jpg` variant (or `--cover-output`):

```bash
python scripts/generate_stills.py \
  --prompt "Wide 35mm establishing plate of a stormy coastal lighthouse at dusk, dramatic rim light, empty dark sky on upper-left, zero text" \
  --output assets/keyart/lighthouse_raw.jpg \
  --size 1920x1080 \
  --bake-title "ASHEN HARBOR" \
  --bake-subtitle "Official Gameplay Reveal" \
  --text-position lower-third
```

### Direct `ffmpeg` Cropping & Overlay Recipe
To crop a `1920x1080` hero still to a **Steam Header Capsule (`920x430`)** or **Vertical Cover (`1080x1920`)** and bake a clean legible title plate:

```bash
# 1. Crop & scale 16:9 hero frame to Steam Header Capsule (920x430) with clean baseline JPEG output
ffmpeg -y -i assets/keyart/hero_raw.jpg \
  -vf "scale=920:430:force_original_aspect_ratio=increase,crop=920:430,drawbox=x=0:y=ih-130:w=iw:h=130:color=black@0.55:t=fill,drawtext=text='ASHEN HARBOR':fontcolor=white:fontsize=52:x=40:y=h-95:shadowcolor=black@0.85:shadowx=2:shadowy=2" \
  -map_metadata -1 -c:v mjpeg -q:v 2 -pix_fmt yuvj420p \
  assets/keyart/steam_header_920x430.jpg

# 2. Crop & scale to 9:16 Vertical Cover (1080x1920) with upper-safe title band
ffmpeg -y -i assets/keyart/hero_raw.jpg \
  -vf "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,drawtext=text='ASHEN HARBOR':fontcolor=white:fontsize=76:x=(w-text_w)/2:y=240:box=1:boxcolor=black@0.55:boxborderw=24:shadowcolor=black@0.85:shadowx=3:shadowy=3" \
  -map_metadata -1 -c:v mjpeg -q:v 2 -pix_fmt yuvj420p \
  assets/keyart/vertical_cover_1080x1920.jpg
```

## 4. Quality Check Before Publishing
- Inspect every capsule/thumbnail at **25% zoom** (simulating mobile feed and Steam store grids) to confirm the silhouette and title remain legible.
- Confirm `-map_metadata -1` and baseline JPEG (`yuvj420p`, `mjpeg`) were applied so store/platform uploaders never choke on oversized EXIF/ICC profiles.
