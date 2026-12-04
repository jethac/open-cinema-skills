---
name: cinema-studio-ui
description: "Launch and operate Open Cinema Studio — the local browser NLE timeline (with Ctrl+J / Cmd+J inline playhead composer), Storyboard Studio (beat sheet + interactive Emotion Wheel + virtual optics), and non-destructive V2V Editing Room UI backed by scripts/studio_server.py."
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
- **Shot Inspector:** Edit shot title, kind (`gameplay` / `cinematic` / `title_card`), API mode (`i2va`, `fl2va`, `full-reference`, `t2va`, `l2va`, `local`), duration, Act, camera/optics notes, reference plates, and multimodal prompt script with live word count and H3 shot-budget ceiling. Supports clip reordering (`←` / `→`) and single-shot dry-run **Re-roll**.
- **Multi-Track Timeline:** Draggable cyan playhead & time ruler, Act markers bar, `V1 Video` proportional-width clip track with live thumbnails and drag-and-drop reorder, `A1 Audio` waveform + VO/dialogue markers, `S1 Subtitles` dialogue/title pills, Act filters, and zoom/fit controls.
- **`Ctrl+J` / `⌘J` Inline Playhead Composer:** Floating command palette over the timeline to compose and insert a new shot right after the playhead (duration slider, gameplay/cinematic/title toggle, camera preset chips, multi-select reference plate thumbnails, Dry-Run vs Live Render via `render_pipeline.py`).

### Workspace 2 — Storyboard Studio (`2`)
- Filterable visual beat-sheet card grid (Act filter, Category filter, live text search) displaying every shot's keyframe thumbnail, timing, lens/aperture spec, and emotional beat.
- **Interactive 8-Emotion Radial Wheel:** Click any sector and concentric intensity ring (`Low` / `Mid` / `Peak`) across `Tension`, `Urgency`, `Resolve`, `Warmth`, `Serenity`, `Awe`, `Melancholy`, and `Dread`.
- **Virtual Optics Selector:** Configure focal length (`24mm`, `35mm`, `50mm`, `85mm`), aperture (`f/1.4`–`f/11`), camera movement preset, and beat tempo, plus click-to-bind reference plates. Double-click any storyboard card to jump straight to that shot in the Timeline NLE.

### Workspace 3 — Editing Room (`3`)
- **Shot Filmstrip:** Displays all clips from `--v2v-manifest` (`edit_session.json`) or automatically derives a non-destructive V2V workspace from the loaded `manifest.json` clips.
- **Before / After Split Preview:** Interactive split-wipe divider (`Split Wipe`, `Source`, `Stack Preview`) with synchronized playback and active layer pipeline HUD.
- **Stacked V2V Layer Stack:** Supports all 8 operations from `scripts/editing_room.py` (`swap_person`, `change_angle`, `change_location`, `move_camera`, `relight`, `inpaint`, `upscale`, `reframe`) with enable/disable toggles, layer reordering (`↑` / `↓`), backend switching (`api` vs `comfy`), reference plate selection, inline prompt editing, and **Render Dry-Run** / **Reassemble Master** CLI execution.

---

## 3. REST & Media API Reference

| Endpoint | Method | Purpose |
| :--- | :--- | :--- |
| `/api/project` | `GET` | Returns manifest JSON, enriched shot metadata & cues, asset URLs, validation summary, computed duration/gameplay metrics, and Editing Room `v2v_manifest`. |
| `/api/manifest` | `POST` | Validates and atomically persists edited `manifest.json` with a `.json.bak` backup. |
| `/api/generate-at-playhead` | `POST` | Runs `scripts/render_pipeline.py` (`--dry-run` safe default when `dry_run=true` or API keys are unset) for a newly composed playhead shot. |
| `/api/export-otio` | `POST` | Invokes `scripts/export_otio.py` and returns the `.otio` file path, clip count, and summary. |
| `/api/editing-room/layer` | `POST` | Mutates V2V layers (`add`, `update`, `toggle`, `delete`, `reorder`) on any shot in the Editing Room session. |
| `/api/editing-room/action` | `POST` | Invokes `scripts/editing_room.py` (`split`, `render`, `reassemble`) and returns structured stdout/stderr output. |
| `/media/<kind>/<relpath>` | `GET` / `HEAD` | Range-capable (`206 Partial Content`) media streamer for `clip`, `staged`, `raw`, `master`, `asset`, `thumb`, and `v2v` resources. |
