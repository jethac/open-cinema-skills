---
name: cinema-studio-ui
description: "Launch and operate Open Cinema Studio — the local browser NLE timeline (with Ctrl+J / Cmd+J playhead composer, live Cost vs Local GPU estimator, 1-click NLE export menu, and Shot QC/Diff inspector), Storyboard Studio (beat sheet + Angles 2.0 3D Camera Gizmo + Emotion Wheel + virtual optics), and non-destructive V2V Editing Room UI (with Draw-to-Edit Brush & SAM2 point masking canvas) backed by scripts/studio_server.py."
---

# Open Cinema Studio (Browser UI)

Launch a local, stdlib-only cinema web studio (`scripts/studio_server.py`) over any `open-cinema-skills` `manifest.json` (and optional Editing Room `edit_session.json`). It pairs a multi-track browser NLE, a visual Storyboard Studio, and a stacked V2V Editing Room directly with `validate_manifest.py`, `render_pipeline.py`, `export_otio.py`, and `editing_room.py`.

---

## 1. Launching the Studio Server

```bash
# Open in your default browser on http://127.0.0.1:8765/
python scripts/studio_server.py --manifest path/to/manifest.json

# Headless / custom port / paired with an Editing Room session
python scripts/studio_server.py \
  --manifest path/to/manifest.json \
  --v2v-manifest path/to/edit_session/edit_session.json \
  --host 127.0.0.1 \
  --port 8765 \
  --no-browser
```

- Uses **Python 3.11+ stdlib only** (`ThreadingHTTPServer`, `json`, `subprocess`, `mimetypes`, `pathlib`) — no Node build step or external Python packages required.
- Streams MP4 clips and master renders with HTTP Range requests (`206 Partial Content`) so `<video>` scrubbing and frame-stepping work smoothly.
- Extracts shot thumbnails lazily into an isolated system temp cache so the project directory is never polluted.
- **Safety:** `manifest.json` is never auto-overwritten on load; clicking **Save** validates the manifest first and writes a `.json.bak` backup before atomic replacement.

---

## 2. Three Integrated Workspaces

### Workspace 1 — Timeline NLE (`1`)
- **Program Monitor:** Switches between **Selected Clip** and **Master Cut**, with Safe-Area/Action-Safe guides toggle, shot info + live dialogue overlay, `Space`/`K` Play/Pause, `J`/`K`/`L` shuttle speed, Left/Right single-frame step, `[`/`]` prev/next shot, and monospace `HH:MM:SS:FF` timecode.
- **Shot Inspector (`Details` | `QC & Diff`):** Edit shot title, kind (`gameplay` / `cinematic` / `title_card`), API mode (`i2va`, `fl2va`, `full-reference`, `t2va`, `l2va`, `local`), duration, Act, camera/optics notes, reference plates, and multimodal prompt script with live word count and H3 shot-budget ceiling. Toggle **`QC & Diff`** to inspect live `ffprobe` clip telemetry (resolution, codec, actual vs target duration, audio stream, H3 cut budget) and a line-by-line diff against the last saved `manifest.json` with 1-click **Revert**. Supports clip reordering (`←` / `→`) and single-shot dry-run **Re-roll**.
- **Multi-Track Timeline:** Draggable cyan playhead & time ruler, Act markers bar, `V1 Video` proportional-width clip track with live thumbnails and drag-and-drop reorder, `A1 Audio` waveform + VO/dialogue markers, `S1 Subtitles` dialogue/title pills, Act filters, and zoom/fit controls.
- **`Ctrl+J` / `⌘J` Inline Playhead Composer & Cost Estimator:** Floating command palette over the timeline to compose and insert a new shot right after the playhead (duration slider, gameplay/cinematic/title toggle, camera preset chips, multi-select reference plate thumbnails, Dry-Run vs Live Render, **Cloud API `/v1/videos` vs Local ComfyUI** backend route toggle, and a live **Compute & Cost Estimator Pill** comparing Cloud API estimate against `$0.00 Local GPU`).
- **1-Click `Export NLE ▾` Menu:** Split/popover menu in the top bar exporting **OpenTimelineIO (`.otio`)**, **Final Cut Pro (`.fcpxml`)**, **Premiere Pro (`.xml` FCP7)**, **Kdenlive Native (`.kdenlive`)**, or **Send to DaVinci Resolve** (`resolve_bridge.py import-otio` with automatic `--mock` fallback if Resolve is closed).

### Workspace 2 — Storyboard Studio (`2`)
- Filterable visual beat-sheet card grid (Act filter, Category filter, live text search) displaying every shot's keyframe thumbnail, timing, lens/aperture spec, and emotional beat.
- **Angles 2.0 — Interactive 3D Camera Gizmo:** Interactive 3D wireframe stage (ground grid, subject prism, orbital azimuth ring, elevation arc, live zoom-responsive frustum cone). Drag to orbit **Azimuth (`-180°` to `+180°`)** and **Elevation (`-45°` to `+80°`)**, scroll or scrub **Zoom (`0.5×` to `3.0×`)**, click 6 quick camera snaps (`Front 0°`, `3/4 Left`, `Profile 90°`, `Back 180°`, `High Iso +40°`, `Low Hero -20°`), inspect the live **Reprojection Prompt Preview**, and apply to the shot or append a `change_angle` V2V layer in one click.
- **Interactive 8-Emotion Radial Wheel:** Click any sector and concentric intensity ring (`Low` / `Mid` / `Peak`) across `Tension`, `Urgency`, `Resolve`, `Warmth`, `Serenity`, `Awe`, `Melancholy`, and `Dread`.
- **Virtual Optics Selector:** Configure focal length (`24mm`, `35mm`, `50mm`, `85mm`), aperture (`f/1.4`–`f/11`), camera movement preset, and beat tempo, plus click-to-bind reference plates. Double-click any storyboard card to jump straight to that shot in the Timeline NLE.

### Workspace 3 — Editing Room (`3`)
- **Shot Filmstrip:** Displays all clips from `--v2v-manifest` (`edit_session.json`) or automatically derives a non-destructive V2V workspace from the loaded `manifest.json` clips.
- **Before / After Split Preview & Draw-to-Edit Mask Canvas:** Interactive split-wipe divider (`Split Wipe`, `Source`, `Stack Preview`) plus **`Draw Mask`** mode overlaying a freehand translucent **Brush Paint** (`8px–80px`) and **SAM2 Point Click** (`+` include / `−` exclude, right-click for `−`) canvas with `Undo`, `Clear`, and **`Apply to Inpaint Layer`** — saving `mask_<shot_id>.png` + `mask_<shot_id>.json` and attaching an `inpaint` layer mapped to `video_inpaint_remove.json`.
- **Stacked V2V Layer Stack + Compact Angles 2.0 Drawer:** Supports all 8 operations from `scripts/editing_room.py` (`swap_person`, `change_angle`, `change_location`, `move_camera`, `relight`, `inpaint`, `upscale`, `reframe`) with a collapsible 3D Angles rig for `change_angle` layers, enable/disable toggles, layer reordering (`↑` / `↓`), backend switching (`api` vs `comfy`), reference plate selection, inline prompt editing, and **Render Dry-Run** / **Reassemble Master** CLI execution.

---

## 3. REST & Media API Reference

| Endpoint | Method | Purpose |
| :--- | :--- | :--- |
| `/api/project` | `GET` | Returns manifest JSON, enriched shot metadata & cues, asset URLs, validation summary, computed duration/gameplay metrics, and Editing Room `v2v_manifest`. |
| `/api/shot-qc?shot_id=<id>` | `GET` | Probes the resolved shot MP4 via `ffprobe` (mtime-cached) returning resolution, codec, fps, actual duration, audio stream, and file size telemetry. |
| `/api/manifest` | `POST` | Validates and atomically persists edited `manifest.json` with a `.json.bak` backup. |
| `/api/generate-at-playhead` | `POST` | Runs `scripts/render_pipeline.py` (`--dry-run` safe default when `dry_run=true`, `backend_route=local`, or API keys are unset) for a newly composed playhead shot. |
| `/api/export-nle` | `POST` | Exports the timeline in `otio`, `fcpxml`, `fcp7xml`, `kdenlive`, or `resolve-import` (with automatic `--mock` fallback if DaVinci Resolve is closed). |
| `/api/export-otio` | `POST` | Backwards-compatible `.otio` export endpoint backed by `scripts/export_otio.py`. |
| `/api/editing-room/layer` | `POST` | Mutates V2V layers (`add`, `update`, `toggle`, `delete`, `reorder`) on any shot in the Editing Room session. |
| `/api/editing-room/mask` | `POST` | Saves drawn `mask_<shot_id>.png` + SAM2 `mask_<shot_id>.json` (`coordinates_positive` / `coordinates_negative`) and attaches/updates an `inpaint` V2V layer (`video_inpaint_remove.json`). |
| `/api/editing-room/action` | `POST` | Invokes `scripts/editing_room.py` (`split`, `render`, `reassemble`) and returns structured stdout/stderr output. |
| `/media/<kind>/<relpath>` | `GET` / `HEAD` | Range-capable (`206 Partial Content`) media streamer for `clip`, `staged`, `raw`, `master`, `asset`, `thumb`, `mask`, and `v2v` resources. |
