# DaVinci Resolve & Kdenlive Interop Reference

## 1. DaVinci Resolve Playhead Bridge (`scripts/resolve_bridge.py`)

`scripts/resolve_bridge.py` connects directly to a running DaVinci Resolve session using Blackmagic's `DaVinciResolveScript` Python module (stdlib-only Python 3.11+).

### Enabling External Scripting in Resolve

1. Open **DaVinci Resolve -> Preferences -> System -> General**.
2. Set **External scripting using** to **Local** (or **Network** if triggering from another machine) and restart Resolve.
3. `resolve_bridge.py` auto-discovers `DaVinciResolveScript` and `fusionscript` across standard OS paths:
   - **Windows**: `%PROGRAMDATA%\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting\Modules`
   - **macOS**: `/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting/Modules`
   - **Linux**: `/opt/resolve/Developer/Scripting/Modules` or `/home/resolve/Developer/Scripting/Modules`
   - Override anytime with `RESOLVE_SCRIPT_API` / `RESOLVE_SCRIPT_LIB` environment variables.
4. For headless CI or testing without Resolve open, pass `--mock` (optionally `--mock-state path/to/state.json`).

### Subcommands

#### `status`
Inspect active project, timeline, FPS, resolution, active video track, and playhead timecode/frame:
```bash
python scripts/resolve_bridge.py status
python scripts/resolve_bridge.py status --mock
```

#### `generate-at-playhead` (Local `Ctrl+J` / `Cmd+J`)
Builds a validated single-shot manifest, runs `scripts/render_pipeline.py` against your configured local or API video backend (`VIDEO_API_BASE_URL` / `VIDEO_MODEL`), imports the rendered MP4 into the `--bin` Media Pool folder, inserts it at the exact playhead frame on `--track`, colors the clip `Blue`, and attaches a timeline marker recording the prompt, mode, model, and seed:

```bash
# Text-to-video directly at playhead
python scripts/resolve_bridge.py generate-at-playhead \
  --prompt "35mm anamorphic dolly push-in on wet cedar porch at dawn" \
  --duration 6 \
  --mode t2va \
  --bin OpenCinema \
  --track 1

# Image-to-video / First-Last frame / Multi-reference
python scripts/resolve_bridge.py generate-at-playhead \
  --prompt "Character turns slowly toward the doorway as warm light spills out" \
  --duration 8 \
  --mode fl2va \
  --image frame_start.png \
  --image frame_end.png \
  --manifest path/to/manifest.json

# Dry-run validation without rendering or modifying Resolve
python scripts/resolve_bridge.py generate-at-playhead \
  --prompt "Test rain shot" --duration 6 --dry-run --mock
```

#### `import-otio`
Imports an `.otio` timeline via Resolve's `MediaPool.ImportTimelineFromFile`. If your Resolve build requires manual timeline import, it automatically imports all referenced `ExternalReference.1` source clips into `--bin` and prints the `File -> Import -> Timeline...` steps:
```bash
python scripts/resolve_bridge.py import-otio --otio path/to/project.otio --bin OpenCinema
```

#### `sync-markers`
Exports timeline markers back into `review_markers.json` and optionally updates shot `review_status` and `review_notes` inside `manifest.json`:
```bash
python scripts/resolve_bridge.py sync-markers --manifest path/to/manifest.json --update-manifest
```

---

## 2. One-Key `Ctrl+J` / `Cmd+J` Playhead Hotkey Setup

Bind a single shortcut inside DaVinci Resolve to trigger `generate-at-playhead` at the current playhead.

### Windows — AutoHotkey v2 (`Ctrl+J` inside Resolve)

Save as `resolve_playhead_gen.ahk` (adjust `<REPO_DIR>` to your local clone of `open-cinema-skills`):

```autohotkey
#Requires AutoHotkey v2.0
#HotIf WinActive("ahk_exe Resolve.exe")
^j:: {
    ib := InputBox("Enter shot prompt (duration defaults to 6s):", "OpenCinema Playhead Gen", "w460 h130")
    if ib.Result != "OK" || Trim(ib.Value) = ""
        return
    prompt := StrReplace(ib.Value, '"', '\"')
    repo := "<REPO_DIR>"
    cmd := Format('python "{1}\scripts\resolve_bridge.py" generate-at-playhead --prompt "{2}" --duration 6 --bin OpenCinema --track 1', repo, prompt)
    Run(cmd, repo, "Hide")
}
#HotIf
```

### macOS — Raycast Script Command or Apple Shortcuts (`Cmd+J`)

1. **Raycast Script Command**: Create `opencinema-playhead.sh` in your Raycast Scripts folder with `@raycast.argument1 { "type": "text", "placeholder": "Shot prompt" }` and bind its hotkey to `Cmd+J` (or `Option+J`):
   ```bash
   #!/bin/bash
   # @raycast.schemaVersion 1
   # @raycast.title OpenCinema Playhead Gen
   # @raycast.mode silent
   # @raycast.argument1 { "type": "text", "placeholder": "Shot prompt" }

   python3 "<REPO_DIR>/scripts/resolve_bridge.py" generate-at-playhead \
     --prompt "$1" \
     --duration 6 \
     --bin OpenCinema \
     --track 1
   ```
2. **Apple Shortcuts**: Add **Ask for Input** (Text) -> **Run Shell Script** calling `python3 "<REPO_DIR>/scripts/resolve_bridge.py" generate-at-playhead --prompt "$1" --duration 6`, then assign a keyboard shortcut in **System Settings -> Keyboard -> Keyboard Shortcuts -> Services**.

### Elgato Stream Deck

1. Drag **System -> Open** (or a **SuperMacro** / shell runner plugin) onto a Stream Deck key in your DaVinci Resolve profile.
2. Point it to a small launcher script (e.g., PowerShell/Bash prompt dialog or a preset `--manifest` + `--image` command) calling `scripts/resolve_bridge.py generate-at-playhead`.
3. Add a second key for `scripts/resolve_bridge.py sync-markers --manifest <path> --update-manifest` to pull editor review flags back to the manifest with one press.

---

## 3. Native Kdenlive MLT XML (`.kdenlive`) & `.otio` Round-Trip Workflows

Kdenlive supports **both** native `.kdenlive` (MLT XML) projects generated by `scripts/kdenlive_bridge.py` and `.otio` timelines exported by `scripts/export_otio.py`.

### Option A: Native `.kdenlive` Project (`kdenlive_bridge.py` — Recommended for Kdenlive)

```bash
python scripts/kdenlive_bridge.py --manifest path/to/manifest.json --output path/to/project.kdenlive
```

What `kdenlive_bridge.py` builds cleanly with Python stdlib only:
- **MLT `<profile>`**: Configured from `defaults.output_size` and `defaults.fps` (including fractional rates like `23.976` -> `24000/1001`).
- **Producers**: Links `renders/staged/<id>.mp4` (preferred) or `renders/clips/<id>.mp4` with relative paths (or `--absolute-paths`), and generates native editable `kdenlivetitle` producers for unrendered `title_card` shots.
- **Three Frame-Locked Tracks**:
  - `V1`: Video shots and title cards in manifest order.
  - `A1`: Audio streams (probed via `ffprobe`) paired with `<blank>` spacers for silent cards.
  - `S1`: Subtitle/HUD `kdenlivetitle` overlays aligned to dialogue and HUD shots.
- **Timeline Guides**: Populates `kdenlive:docproperties.guides` at Act and `gameplay` / `cinematic` / `title_card` boundaries.
- **Validation**: Automatically verifies well-formed XML, producer ID resolution, and exact frame parity across `V1`, `A1`, and `S1` (can be checked without writing disk output via `--dry-run`).

### Option B: OpenTimelineIO Import (Kdenlive 24.02+)

1. Export with `--absolute-paths` if Kdenlive is launched from a different working directory than the manifest:
   ```bash
   python scripts/export_otio.py path/to/manifest.json --output path/to/project.otio --absolute-paths
   ```
2. Open `project.otio` in Kdenlive (**File -> Open...** or **Project -> OpenTimelineIO**).

### Round-Trip Re-Render Workflow (Resolve & Kdenlive)

1. Flag shots in the NLE (in Resolve, place `Red` / `Yellow` timeline markers; in Kdenlive, note shot IDs from clip names or guides).
2. In Resolve, run `python scripts/resolve_bridge.py sync-markers --manifest manifest.json --update-manifest`.
3. Re-render flagged shots:
   ```bash
   python scripts/render_pipeline.py manifest.json --shots s07 --force
   ```
4. Reload or relink in Resolve/Kdenlive — because output filenames stay `<shot_id>.mp4`, the timeline updates in place.

---

## 4. Importing `.otio` into DaVinci Resolve (Manual / Offline Rough Cut)

1. Export with relative or absolute paths:
   ```bash
   python scripts/export_otio.py path/to/manifest.json --output path/to/project.otio
   ```
2. In DaVinci Resolve, open the **Edit** or **Media** page.
3. Choose **File -> Import -> Timeline...** (`Ctrl+Shift+I` / `Cmd+Shift+I`) and select `project.otio` (or run `resolve_bridge.py import-otio --otio project.otio`).
4. Ensure **Automatically import source clips into media pool** is checked so `V1` and `A1` link directly to `renders/staged/*.mp4` and `renders/clips/*.mp4`.
5. If importing an offline `--no-missing-error` rough cut, clips without media appear as offline placeholders; once rendered, right-click the bin and choose **Relink Clips...** pointing at `renders/staged/` or `renders/clips/`.

---

## 5. Premiere Pro & Final Cut Pro

- **Adobe Premiere Pro**: Use an OTIO-compatible bridge (e.g., `otioconvert` to FCP7 XML `.xml`) if native `.otio` import is not enabled in your build.
- **Final Cut Pro**: Convert `.otio` to `.fcpxml` via `otioconvert` (`otio-fcpxml-adapter`) while preserving `V1`/`A1` structure and `Marker.2` annotations.

---

## 6. Marker & Metadata Conventions

### Timeline Structure Markers (`.otio` & `.kdenlive` Guides)

| Field / Color | Meaning |
| --- | --- |
| `GREEN` marker / guide type `2` | Transition to `gameplay` shot or Act start |
| `BLUE` marker / guide type `1` | Transition to `cinematic` shot or Act start |
| `ORANGE` / `YELLOW` marker / guide type `3` | `title_card` chapter/intertitle boundary |
| `clip.metadata["open_cinema"]` | `{shot_id, act, title, category, mode, prompt, first_frame, reference_images, hud}` |

### Review Sync Marker Colors (`resolve_bridge.py sync-markers`)

| Resolve Marker Color | `review_markers.json` Category | `manifest.json` `review_status` |
| --- | --- | --- |
| `Red` / `Rose` / `Pink` | `reshoot` | `reshoot` |
| `Yellow` / `Lemon` / `Sand` | `revise` | `revise` |
| `Green` / `Mint` | `approved` | `approved` |
| `Blue` / `Cyan` / `Purple` | `note` (including `generate-at-playhead` metadata) | `noted` |
