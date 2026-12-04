---
name: shot-qc
description: "Run automated post-render shot QC (ffprobe metadata, black/freeze/silence detection, and 3-frame inspection strips) after render_pipeline.py and before assemble_trailer.py, judge camera grammar and continuity, and issue targeted --shots ... --force re-rolls."
---

# Shot QC & Continuity Judge

Verify every rendered clip deterministically **after** `render_pipeline.py` and **before** `assemble_trailer.py` so broken camera angles, frozen frames, duration drift, or silent audio are caught and re-rolled before final assembly.

Read [qa-rubric.md](references/qa-rubric.md) for the full director checklist and Pass/Warn/Fail thresholds.

## 1. Automated Post-Render QC (`qc_clips.py`)

```bash
# Run full automated QC + generate 3-frame (10% / 50% / 90%) strips
python scripts/qc_clips.py <path/to/manifest.json> \
  [--clips-dir DIR] \
  [--out-dir DIR] \
  [--strips | --no-strips]
```

What `qc_clips.py` checks for every non-`title_card` shot in the manifest:

- **Presence & Probe (`ffprobe`):** Verifies `<shot_id>.mp4` exists and reads actual duration, resolution, FPS, and audio stream presence.
- **Duration Drift:** Compares actual duration against `shot["duration_sec"]` (`WARN` if `> 1.2s` off; `FAIL` if missing or `< 50%` of target).
- **Signal Anomalies (`ffmpeg`):**
  - `blackdetect=d=0.5` — detects blackouts or dead fades (`>= 0.5s`).
  - `freezedetect=n=0.003:d=2.0` — detects stalled/frozen video (`>= 2.0s`).
  - `silencedetect=n=-45dB:d=2.5` — detects extended dead audio (`>= 2.5s`) or missing audio streams.
- **3-Frame Inspection Strips (`--strips`, enabled by default):** Extracts frames at `10%`, `50%`, and `90%` of clip duration into `<out-dir>/<shot_id>_strip.jpg` with shot ID, timestamp, and QC status burned into the footer.
- **Outputs:** Writes `<out-dir>/qc_report.json`, prints a summary table, and prints a ready-to-paste `render_pipeline.py --shots ... --force` command for any `FAIL` or `WARN` shots.

## 2. Visual Strip Inspection Workflow

Automated signal checks catch missing files, black frames, freezes, and silence — **they do not catch directorial breaks**. Always inspect the generated `*_strip.jpg` images against [qa-rubric.md](references/qa-rubric.md):

1. **Camera Grammar Lock:** Confirm `gameplay` shots stay strictly in their intended elevated/isometric angle across `10% -> 50% -> 90%` without dropping into eye-level close-ups or unplanned cuts. Confirm `cinematic` shots match their specified lens, framing, and beat progression.
2. **Identity & Wardrobe Continuity:** Verify recurring characters keep consistent facial structure, hair, wardrobe, and key props (e.g., wrist bandages, tools, vehicles) across adjacent shots.
3. **Motion & Physics:** Check that the three frames show plausible progression rather than sudden teleportation, morphing geometry, or rubbery limbs.
4. **Typography & HUD Hygiene:** Reject raw clips that hallucinate garbled signage or fake HUD boxes where `assemble_trailer.py` will composite clean overlays.

## 3. Targeted Re-Rolls

Re-render only the failed or visually rejected shot IDs without touching passing clips:

```bash
# Re-roll specific shots flagged by qc_clips.py or visual strip review
python scripts/render_pipeline.py <path/to/manifest.json> --shots s04,s11 --force

# Re-run QC on the updated clips
python scripts/qc_clips.py <path/to/manifest.json>

# Proceed to master assembly once all shots pass
python scripts/assemble_trailer.py <path/to/manifest.json> --contact-sheet
```

If a shot fails repeatedly for camera-angle drift or continuity breaks, tighten its prompt anchors (camera pitch/distance lock, `first_frame` / `reference_images`, or explicit `retention_analysis`) before re-rolling with `--force`.
