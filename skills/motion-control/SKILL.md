---
name: motion-control
description: "Drive a static character hero plate with a performance motion video (Motion Control via drive) or swap the performer inside existing footage with a target character while preserving lighting and scene geometry (Recast via recast) using scripts/motion_transfer.py, /v1/videos full-reference, ComfyUI (MimicMotion / Wan 2.2 VACE), or Editing Room swap_person layers."
---

# Motion Control & Recast (Character Swap)

Transfer real-world human movement onto static character plates (`drive`) or seamlessly replace an on-screen performer inside existing video (`recast`) via `scripts/motion_transfer.py`.

Read [motion-and-recast.md](references/motion-and-recast.md) for framing alignment rules, ComfyUI custom-node requirements (`DWPreprocessor`, `MimicMotion`, `SAM2` + `WanVaceToVideo`), `--set` overrides, and `editing_room.py` layer integration.

---

## 1. Two Core Workflows (`scripts/motion_transfer.py`)

| Subcommand | Purpose | Inputs | Backends |
| :--- | :--- | :--- | :--- |
| `drive` | **Motion Control** — transfer dance, gesture, combat, or walk-cycle motion from a reference clip onto a static hero character image | `--character`, `--motion-video`, `--motion-type` | `api` (`full-reference`), `comfy` (`mimicmotion_pose_drive.json`) |
| `recast` | **Recast (Character Swap)** — replace the performer in an existing clip with a target character while preserving blocking, lighting, and background | `--source-video`, `--target-character` | `api` (`full-reference`), `comfy` (`wan22_vace_recast.json`), `--emit-editing-room-layer` |

---

## 2. Motion Control (`drive`)

Use `drive` when you have a static character turnaround/hero plate and want them to perform choreography, combat beats, hand gestures, or a walk cycle captured in a driving video:

```bash
# 1. Hosted /v1/videos full-reference manifest + payload preview (dry-run)
python scripts/motion_transfer.py drive \
  --character assets/characters/hero_plate.png \
  --motion-video assets/motion/sword_combo.mp4 \
  --motion-type combat \
  --backend api \
  --dry-run

# 2. Local ComfyUI DWPose + MimicMotion pose-driven transfer
python scripts/motion_transfer.py drive \
  --character assets/characters/hero_plate.png \
  --motion-video assets/motion/dance_take.mp4 \
  --motion-type dance \
  --backend comfy \
  --output renders/hero_dance.mp4
```

Supported `--motion-type` presets: `dance`, `gesture`, `combat`, `walk-cycle`, `custom`.

---

## 3. Recast — Character Swap (`recast`)

Use `recast` when an existing shot already has the right camera move, lighting, and blocking, and you want to swap only the subject's identity and wardrobe:

```bash
# 1. Hosted /v1/videos full-reference manifest (dry-run)
python scripts/motion_transfer.py recast \
  --source-video shots/shot_003.mp4 \
  --target-character assets/characters/new_lead.png \
  --backend api \
  --dry-run

# 2. Local ComfyUI SAM2 subject mask + Wan 2.2 VACE character swap
python scripts/motion_transfer.py recast \
  --source-video shots/shot_003.mp4 \
  --target-character assets/characters/new_lead.png \
  --backend comfy \
  --subject-coords '[{"x": 640, "y": 360}]' \
  --output renders/shot_003_recast.mp4

# 3. Emit a drop-in swap_person layer for scripts/editing_room.py
python scripts/motion_transfer.py recast \
  --source-video edit_session/shots/shot_003.mp4 \
  --target-character assets/characters/new_lead.png \
  --session-file edit_session/edit_session.json \
  --shot shot_003 \
  --emit-editing-room-layer
```

---

## 4. Production Guardrails

- **Match shot scale between plate and motion clip:** Pair full-body driving videos with full-body `--character` hero plates (`drive`), and medium close-up motion clips with medium close-up plates; mismatched framing causes limb stretching.
- **Point SAM2 directly at the subject on frame 0 (`--subject-coords`):** When running `recast --backend comfy` on multi-person scenes, supply frame-0 pixel coordinates `[{"x": ..., "y": ...}]` of the performer to replace.
- **Inspect `ffprobe` metadata automatically:** When `--motion-video` or `--source-video` exists on disk, `motion_transfer.py` probes duration, resolution, and FPS automatically to align `WanVaceToVideo` frame counts (`4k + 1`) and `VHS_VideoCombine` frame rates.
- **Combine with Editing Room for multi-minute timelines:** Use `--emit-editing-room-layer` to stack `swap_person` cleanly onto a single split shot inside `edit_session.json` without re-rendering neighboring cuts.
