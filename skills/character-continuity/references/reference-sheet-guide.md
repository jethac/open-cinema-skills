# Reference Sheet & Multi-Asset Anchoring Guide

## 1. Building Reusable Character Sheets

When creating new character reference plates for an image generator:
1. State the exact sheet format (`3D PBR character model turnaround sheet` or `photographic identity sheet`).
2. Lock rendering style first (e.g., *Prestige Idealized Stylized-Realism PBR, 7.6–8 head proportions, subsurface skin, stranded hair, neutral studio overcast key light, zero toon outlines*).
3. Lock concrete physical anchors: age range, height/build, hair length/part/color, face structure, eyes, scars or distinctive marks.
4. Lock wardrobe & silhouette: fabrics, layering, footwear, props.
5. Request a clean panel layout: full-body front, 3/4 view, side profile, back view (plus optional expression row if used for 35mm close-ups).

## 2. Multi-Reference Tagging for MiniMax H3

When passing multiple assets to MiniMax H3 (`Full-Reference` mode):
- Use `<Picture 1>` ONLY for a concrete **frame/composition anchor** (first frame, last frame, or storyboard layout).
- Use `<Subject 1>`, `<Subject 2>` for **reusable characters, outfits, or props** extracted from turnaround/lineup plates, explicitly naming which picture supplies them:
  ```text
  subject_definitions:
  <Subject 1>: The retired operator protagonist from Picture 2 (tall athletic build, short dark rain-damp hair, light stubble, damp olive-charcoal flannel overshirt, henley, dark jeans, leather boots).
  <Picture 1>: Elevated 3/4 isometric farmstead layout at rain dawn (exact starting frame at 0.00s).
  ```
- Keep subject references to **1–3 high-signal plates** per clip; flooding a prompt with 8 unrelated images causes style averaging.

## 3. Last-Frame Chaining Across Long Gameplay Sequences

For multi-clip continuous gameplay stretches (e.g., walking from the farmstead across the yard to the river pier):
- Set `"chain_from": "s02"` on clip `s03`.
- `render_pipeline.py` extracts the exact final frame of `s02.mp4` (`ffmpeg -sseof -0.1 ...`) into `renders/chained/s03_first_frame.png` and passes it as `first_frame` for `s03`.
- Combine with a 0.2s audio crossfade and hard cut (or seamless motion continuation) in `assemble_trailer.py`.
