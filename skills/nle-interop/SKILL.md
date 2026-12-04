---
name: nle-interop
description: "Export any open-cinema-skills manifest.json to OpenTimelineIO (.otio) for round-trip editing in DaVinci Resolve, Kdenlive, Premiere Pro, or Final Cut Pro, inspect embedded shot markers and prompts, and trigger targeted shot re-renders."
---

# NLE Interop (OpenTimelineIO)

Round-trip `open-cinema-skills` productions between `manifest.json` and non-linear editors (DaVinci Resolve, Kdenlive, Adobe Premiere Pro, Final Cut Pro) using OpenTimelineIO (`.otio`) with zero external Python dependencies.

Read [resolve-and-kdenlive.md](references/resolve-and-kdenlive.md) for concrete import steps, marker/metadata conventions, and DaVinci Resolve Python Scripting API integration.

## 1. Exporting a Timeline (`export_otio.py`)

```bash
# Export using rendered clips (prefers renders/staged/<id>.mp4, falls back to renders/clips/<id>.mp4)
python scripts/export_otio.py <path/to/manifest.json> --output <path/to/project.otio>

# Export an offline rough-cut timeline before all shots are rendered (uses MissingReference.1)
python scripts/export_otio.py <path/to/manifest.json> --output <path/to/rough_cut.otio> --no-missing-error

# Export with absolute file:// URIs (useful when moving .otio across directories)
python scripts/export_otio.py <path/to/manifest.json> --output <path/to/project.otio> --absolute-paths
```

### Track & Clip Layout

- **`V1` (`Video`)**: One `Clip.2` per shot in manifest playback order. Prefers `renders/staged/<id>.mp4` (preserving burned-in HUD overlays and title cards) and falls back to `renders/clips/<id>.mp4`.
- **`A1` (`Audio`)**: Paired `Clip.2` entries for clips with an audio stream (probed via `ffprobe`) and exact-duration `Gap.1` entries for silent clips/title cards so audio stays frame-locked to `V1`.
- **Markers (`Marker.2`)**: Placed at every Act change and `gameplay` / `cinematic` / `title_card` transition:
  - `GREEN`: `gameplay`
  - `BLUE`: `cinematic`
  - `ORANGE`: `title_card`

## 2. Inspecting Metadata & Re-Rendering Shots

Every `V1` clip embeds its full production provenance under `metadata["open_cinema"]`:

- `shot_id`, `act`, `title`, `category`, `mode`
- `prompt`, `first_frame`, `reference_images`, `hud`

When an editor flags a shot in the NLE, re-render just that shot and re-stage or relink:

```bash
# Re-render a single shot from the manifest
python scripts/render_pipeline.py <path/to/manifest.json> --shots s07 --force

# Re-assemble staged clips (HUD + title cards) or master MP4
python scripts/assemble_trailer.py <path/to/manifest.json> --output <path/to/master.mp4>
```

If `--output` points to the same `.otio` path and file names remain `<shot_id>.mp4`, DaVinci Resolve and Kdenlive automatically pick up updated renders on reload/relink.
