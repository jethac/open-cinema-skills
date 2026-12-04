---
name: nle-interop
description: "Round-trip open-cinema-skills productions with DaVinci Resolve, Kdenlive, Premiere Pro, and Final Cut Pro via OpenTimelineIO (.otio), native Kdenlive MLT XML (.kdenlive), and a live DaVinci Resolve playhead bridge (resolve_bridge.py) for local Ctrl+J / Cmd+J generation and marker sync."
---

# NLE Interop (Resolve, Kdenlive & OpenTimelineIO)

Round-trip `open-cinema-skills` productions between `manifest.json` and professional non-linear editors (DaVinci Resolve, Kdenlive, Adobe Premiere Pro, Final Cut Pro) with zero external Python dependencies and zero cloud lock-in.

Read [resolve-and-kdenlive.md](references/resolve-and-kdenlive.md) for concrete setup steps, hotkey bindings (AutoHotkey on Windows, Raycast/Shortcuts on macOS, Stream Deck), marker conventions, and Kdenlive native `.kdenlive` + `.otio` workflows.

## 1. DaVinci Resolve Playhead Bridge (`resolve_bridge.py`)

Connect directly to a running DaVinci Resolve session (via auto-discovered `DaVinciResolveScript`, or `--mock` for offline CI/testing):

```bash
# Inspect active Resolve project, timeline, FPS, resolution, track, and playhead timecode
python scripts/resolve_bridge.py status [--mock]

# Local Ctrl+J / Cmd+J equivalent: generate a shot and insert it at the playhead
python scripts/resolve_bridge.py generate-at-playhead \
  --prompt "Slow 35mm dolly push-in on a rain-soaked neon alley" \
  --duration 6 \
  --mode t2va \
  --bin OpenCinema \
  --track 1 \
  [--image keyframe.png] [--video motion_ref.mp4] [--manifest path/to/manifest.json] [--dry-run] [--mock]

# Import an .otio timeline into Resolve (with Media Pool fallback guidance if needed)
python scripts/resolve_bridge.py import-otio --otio path/to/project.otio [--mock]

# Export Resolve timeline review markers (Red=reshoot, Yellow=revise, Green=approved) back to JSON / manifest
python scripts/resolve_bridge.py sync-markers --manifest path/to/manifest.json [--update-manifest] [--mock]
```

## 2. Native Kdenlive MLT XML Bridge (`kdenlive_bridge.py`)

Generate a self-contained `.kdenlive` (MLT XML) project directly from any `manifest.json`, with configured `<profile>`, `V1` / `A1` / `S1` tracks, native `kdenlivetitle` title cards & overlays, and timeline guides:

```bash
# Convert manifest.json into a Kdenlive project file
python scripts/kdenlive_bridge.py --manifest path/to/manifest.json --output path/to/project.kdenlive

# Validate profile, producer links, and V1/A1/S1 frame parity without writing disk output
python scripts/kdenlive_bridge.py --manifest path/to/manifest.json --output path/to/project.kdenlive --dry-run
```

## 3. Exporting OpenTimelineIO (`export_otio.py`)

```bash
# Export using rendered clips (prefers renders/staged/<id>.mp4, falls back to renders/clips/<id>.mp4)
python scripts/export_otio.py path/to/manifest.json --output path/to/project.otio

# Export an offline rough-cut timeline before all shots are rendered (uses MissingReference.1)
python scripts/export_otio.py path/to/manifest.json --output path/to/rough_cut.otio --no-missing-error

# Export with absolute file:// URIs (useful when moving .otio across directories)
python scripts/export_otio.py path/to/manifest.json --output path/to/project.otio --absolute-paths
```

### Track & Clip Layout

- **`V1` (`Video`)**: One `Clip.2` (or MLT `producer`) per shot in manifest playback order. Prefers `renders/staged/<id>.mp4` (preserving burned-in HUD overlays and title cards) and falls back to `renders/clips/<id>.mp4`.
- **`A1` (`Audio`)**: Paired audio entries for clips with an audio stream (probed via `ffprobe`) and exact-duration gaps/blanks for silent clips/title cards so audio stays frame-locked to `V1`.
- **`S1` (`Overlays / Subtitles`, `.kdenlive`)**: Dialogue/HUD title overlays aligned frame-for-frame with `V1`.
- **Markers & Guides**: Placed at every Act change and `gameplay` / `cinematic` / `title_card` transition:
  - `GREEN`: `gameplay`
  - `BLUE`: `cinematic`
  - `ORANGE` / `YELLOW`: `title_card`

## 4. Targeted Shot Re-Rendering

Every `V1` clip embeds its production provenance under `metadata["open_cinema"]` (`.otio`) or `open_cinema:*` producer properties (`.kdenlive`). After running `resolve_bridge.py sync-markers --manifest path/to/manifest.json --update-manifest`, re-render flagged shots:

```bash
# Re-render a single shot from the manifest
python scripts/render_pipeline.py path/to/manifest.json --shots s07 --force

# Re-assemble staged clips (HUD + title cards) or master MP4
python scripts/assemble_trailer.py path/to/manifest.json --output path/to/master.mp4
```

If file names remain `<shot_id>.mp4`, DaVinci Resolve and Kdenlive automatically pick up updated renders on reload/relink.
