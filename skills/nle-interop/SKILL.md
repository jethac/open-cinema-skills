---
name: nle-interop
description: "Round-trip open-cinema-skills productions with DaVinci Resolve, Kdenlive, Premiere Pro, and Final Cut Pro via OpenTimelineIO (.otio), native Kdenlive MLT XML (.kdenlive), and a live DaVinci Resolve playhead bridge (resolve_bridge.py) for local Ctrl+J / Cmd+J generation and marker sync."
---

# NLE Interop (Resolve, Kdenlive & OpenTimelineIO)

Round-trip `open-cinema-skills` productions between `manifest.json` and professional non-linear editors (DaVinci Resolve, Kdenlive, Adobe Premiere Pro, Final Cut Pro) with zero external Python dependencies and zero cloud lock-in.

Read [resolve-and-kdenlive.md](references/resolve-and-kdenlive.md) for Resolve/Kdenlive setup steps, hotkey bindings, and marker conventions, and [premiere-and-fcp.md](references/premiere-and-fcp.md) for Adobe Premiere Pro (`xmeml` v5 `.xml`) and Final Cut Pro (`fcpxml` v1.11 `.fcpxml`) workflows, rational frame math, and relinking tips.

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

## 3. Exporting Timeline Files (`export_otio.py`)

`export_otio.py` supports `.otio` (OpenTimelineIO), `.fcpxml` (Final Cut Pro X v1.11), and `.xml` (Premiere Pro / FCP7 `xmeml` v5) using Python 3.11+ stdlib only — no external `otioconvert` required. The output format is auto-detected from `--output` (`.fcpxml` -> `fcpxml`, `.xml` -> `fcp7xml`, else `otio`), or set explicitly via `--format`:

```bash
# Export using rendered clips (prefers renders/staged/<id>.mp4, falls back to renders/clips/<id>.mp4)
python scripts/export_otio.py path/to/manifest.json --output path/to/project.otio

# Export 1-click Final Cut Pro X timeline (.fcpxml v1.11)
python scripts/export_otio.py path/to/manifest.json --output path/to/project.fcpxml

# Export 1-click Adobe Premiere Pro / DaVinci Resolve timeline (FCP7 XML xmeml v5)
python scripts/export_otio.py path/to/manifest.json --output path/to/project.xml

# Explicit --format override & offline rough-cut before all shots are rendered
python scripts/export_otio.py path/to/manifest.json --output path/to/rough_cut.xml --format fcp7xml --no-missing-error

# Export .otio with absolute file:// URIs (useful when moving .otio across directories)
python scripts/export_otio.py path/to/manifest.json --output path/to/project.otio --absolute-paths
```

### Importing into Premiere Pro & Final Cut Pro

- **Adobe Premiere Pro**: **File > Import...** and select the exported `.xml` (`xmeml` v5) file. Creates a sequence with frame-locked `V1` video, stereo `A1`/`A2` linked audio, `file://localhost/` media paths, and Act/category/prompt markers.
- **Final Cut Pro**: **File > Import > XML...** and select the exported `.fcpxml` (v1.11) file. Creates a Library/Event/Project `<spine>` with rational `frameDuration`, `<asset-clip>` entries, `<title>` cards, nested `<marker>` / `<keyword>` metadata, and `<caption role="iTT">` dialogue captions.

See [premiere-and-fcp.md](references/premiere-and-fcp.md) for rational frame math, media relinking, and round-trip re-render details.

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
