# DaVinci Resolve & Kdenlive Interop Reference

## 1. Importing `.otio` into DaVinci Resolve

DaVinci Resolve (18.5+ / 19+) supports OpenTimelineIO natively without plugins:

1. Export with relative or absolute paths:
   ```bash
   python scripts/export_otio.py manifest.json --output project.otio
   ```
2. In DaVinci Resolve, open the **Edit** or **Media** page.
3. Choose **File -> Import -> Timeline...** (`Ctrl+Shift+I` / `Cmd+Shift+I`) and select `project.otio`.
4. Ensure **Automatically import source clips into media pool** is checked so `V1` and `A1` link directly to `renders/staged/*.mp4` and `renders/clips/*.mp4`.
5. If importing an offline `--no-missing-error` rough cut, clips without media appear as offline placeholders; once rendered, right-click the bin and choose **Relink Clips...** pointing at `renders/staged/` or `renders/clips/`.

## 2. Importing `.otio` into Kdenlive

Kdenlive (24.02+) includes built-in OTIO import/export via **File -> Open** or **Project -> Import/Export OpenTimelineIO**:

1. Export with `--absolute-paths` if Kdenlive is launched from a different working directory than the manifest:
   ```bash
   python scripts/export_otio.py manifest.json --output project.otio --absolute-paths
   ```
2. Open `project.otio` in Kdenlive (**File -> Open...** or **File -> Import -> OpenTimelineIO** depending on version).
3. `V1` and `A1` populate with frame-accurate `source_range` trims and `Gap.1` spacers for silent title cards.

## 3. Premiere Pro & Final Cut Pro

- **Adobe Premiere Pro**: Use an OTIO-compatible bridge (e.g., `otioconvert` to FCP7 XML `.xml`) if native `.otio` import is not enabled in your build.
- **Final Cut Pro**: Convert `.otio` to `.fcpxml` via `otioconvert` (`otio-fcpxml-adapter`) while preserving `V1`/`A1` structure and `Marker.2` annotations.

## 4. Marker & Metadata Conventions

| Field / Color | Meaning |
| --- | --- |
| `GREEN` marker | Transition to `gameplay` shot or Act start |
| `BLUE` marker | Transition to `cinematic` shot or Act start |
| `ORANGE` marker | `title_card` chapter/intertitle boundary |
| `clip.metadata["open_cinema"]` | `{shot_id, act, title, category, mode, prompt, first_frame, reference_images, hud}` |

## 5. DaVinci Resolve Python Scripting API: Playhead Re-Render Snippet

Run this from Resolve's **Workspace -> Console -> Py3** (or an external Python session connected to `DaVinciResolveScript`) to re-render the clip under the playhead via `render_pipeline.py` and import the refreshed clip into the active bin:

```python
import subprocess
from pathlib import Path

# Connect to running DaVinci Resolve instance
resolve = app.GetResolve()  # available inside Resolve Console; externally use DaVinciResolveScript.scriptapp("Resolve")
project = resolve.GetProjectManager().GetCurrentProject()
timeline = project.GetCurrentTimeline()
media_pool = project.GetMediaPool()

# Identify clip under playhead on V1
item = timeline.GetCurrentVideoItem()
if item is None:
    raise RuntimeError("No video clip under the playhead.")

clip_name = item.GetName()  # e.g. "s07 — Main Street Dusk & Foreclosure Notices"
shot_id = clip_name.split(" ", 1)[0].strip()

repo_dir = Path("B:/dev/skills/open-cinema-skills")
manifest = Path("B:/dev/my-project/manifest.json")

# Re-render just the selected shot
subprocess.run(
    ["python", str(repo_dir / "scripts" / "render_pipeline.py"), str(manifest), "--shots", shot_id, "--force"],
    check=True,
)

# Import / refresh the newly rendered clip into the current Media Pool bin
new_clip_path = manifest.parent / "renders" / "clips" / f"{shot_id}.mp4"
imported = media_pool.ImportMedia([str(new_clip_path)])
if imported:
    # Append to current timeline or replace in bin
    media_pool.AppendToTimeline(imported)
    print(f"Re-rendered and added {shot_id} ({new_clip_path}) to timeline.")
```
