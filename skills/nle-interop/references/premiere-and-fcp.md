# Adobe Premiere Pro & Final Cut Pro Interop Reference

`scripts/export_otio.py` exports any `manifest.json` directly to **Premiere Pro (`xmeml` v5 `.xml`)**, **Final Cut Pro (`fcpxml` v1.11 `.fcpxml`)**, or **OpenTimelineIO (`.otio`)** using Python 3.11+ stdlib only (`xml.etree.ElementTree`, `fractions.Fraction`, `urllib.parse`) — no `otioconvert` or external `opentimelineio` package required.

## 1. Format Selection & CLI Usage

`--format` accepts `otio`, `fcpxml`, or `fcp7xml`. When omitted, the format is auto-detected from `--output`:

| Extension | Resolved `--format` | Target NLEs |
|---|---|---|
| `.fcpxml` | `fcpxml` (`fcpxml` v1.11) | Final Cut Pro X |
| `.xml` | `fcp7xml` (`xmeml` v5) | Adobe Premiere Pro, DaVinci Resolve (FCP7 XML) |
| `.otio` (or other) | `otio` (`Timeline.1`) | DaVinci Resolve, Kdenlive, OTIO tools |

```bash
# Auto-detected Final Cut Pro X (.fcpxml v1.11)
python scripts/export_otio.py path/to/manifest.json --output path/to/project.fcpxml

# Auto-detected Adobe Premiere Pro (.xml xmeml v5)
python scripts/export_otio.py path/to/manifest.json --output path/to/project.xml

# Explicit --format overrides file extension
python scripts/export_otio.py path/to/manifest.json --output path/to/timeline.out --format fcpxml

# Offline rough-cut before all shots are rendered
python scripts/export_otio.py path/to/manifest.json --output path/to/rough_cut.xml --no-missing-error
```

Every XML export runs `validate_xml_export(xml_text, fmt)` before writing to disk, verifying XML well-formedness, clip count parity against `manifest.json`, and exact timeline duration parity.

---

## 2. Adobe Premiere Pro (`xmeml` v5 `.xml`)

### Importing into Premiere Pro
1. Open your Premiere Pro project (or create a new empty project).
2. Choose **File > Import...** (Ctrl+I / Cmd+I) and select the exported `.xml` file.
3. Premiere Pro creates a new Sequence matching the manifest's `defaults.fps` and `defaults.output_size` (or `defaults.resolution`), with:
   - **`V1` Video Track**: Sequential `<clipitem>` elements with exact `start`/`end`/`in`/`out` frame boundaries.
   - **`A1` / `A2` Stereo Audio Tracks**: Linked `<clipitem>` elements (`<link>` bidirectionally bound to `V1`) for every shot with an audio stream.
   - **Clip Markers**: `<marker>` entries recording `Act <N> — <category>`, category color tag (`GREEN` gameplay, `BLUE` cinematic, `ORANGE` title_card), and a prompt excerpt.

### Premiere Pro Relinking Tips
- `xmeml` v5 `<pathurl>` uses `file://localhost/<posix-path>` URIs (e.g. `file://localhost/D:/projects/trailer/renders/staged/s01.mp4`).
- If you move the project folder to another machine or drive, Premiere Pro's **Link Media** dialog will match by filename (`<shot_id>.mp4`) automatically if **Relink others automatically** is checked.
- Prefer `renders/staged/<shot_id>.mp4` (default priority over `renders/clips/<shot_id>.mp4`) when you want burned-in HUD overlays and title cards preserved on `V1`.

---

## 3. Final Cut Pro (`fcpxml` v1.11 `.fcpxml`)

### Importing into Final Cut Pro
1. Open Final Cut Pro and select or create a Library/Event.
2. Choose **File > Import > XML...** and select the exported `.fcpxml` file.
3. Final Cut Pro creates an Event and Project containing a `<sequence>` on `<spine>` with:
   - **`<format id="r1">`**: Rational `frameDuration` (e.g. `100/2400s` for 24fps) and exact `width`/`height`.
   - **`<asset>` & `<asset-clip>`**: Sequential clips referencing `file:///` URIs with `hasVideo="1"` and `hasAudio` probed via `ffprobe`.
   - **`<title>`**: Native `Basic Title` (`r_title`) elements for `category: "title_card"` shots, preserving headline text and timeline duration.
   - **Markers, Keywords & Captions**: Nested `<marker>` (`Act | category | title` + prompt excerpt), `<keyword>` (`Act <N>, <category>`), and `<caption role="iTT">` elements extracted from `<d>...</d>` dialogue tags in shot prompts.

### Final Cut Pro Relinking Tips
- If clips appear offline after moving media across volumes, select the Event or Project in Final Cut Pro and run **File > Relink Files > Original Media...**, then point to `renders/staged/` (or `renders/clips/`).
- Keep `<shot_id>.mp4` filenames unchanged so Final Cut Pro matches every `<asset>` automatically.

---

## 4. Rational Frame Math

To avoid floating-point drift on long timelines (e.g. 5-minute+ trailers):
- **`fractions.Fraction` Engine**: `export_otio.py` converts `defaults.fps` to an exact rational frame duration:
  - Integer frame rates (`24`, `25`, `30`, `48`, `50`, `60`): `frame_dur = Fraction(1, fps)` (`100/2400s` in FCPXML `frameDuration` for 24fps, `ntsc=FALSE` in `xmeml`).
  - NTSC drop-frame rates (`23.976`, `29.97`, `59.94`): `Fraction(1001, 24000)`, `Fraction(1001, 30000)`, `Fraction(1001, 60000)` (`ntsc=TRUE` in `xmeml`).
- Every clip's `offset` and `duration` in FCPXML is accumulated using exact `Fraction` arithmetic so `<sequence duration="...">` equals the exact sum of `<spine>` children.

---

## 5. Round-Trip Re-Render Workflow

1. **Edit & Review in Premiere Pro / Final Cut Pro**: Trim, reorder, or inspect markers (`Act` + `category` + prompt excerpt) on the imported timeline.
2. **Re-render Flagged Shots**:
   ```bash
   python scripts/render_pipeline.py path/to/manifest.json --shots s07 --force
   ```
3. **Automatic Reload**: Because `<shot_id>.mp4` filenames stay stable in `renders/clips/` and `renders/staged/`, Premiere Pro and Final Cut Pro automatically pick up the updated renders (or relink in one click) without re-importing the timeline.
4. **Re-export After Manifest Timing Changes**: Re-run `export_otio.py` to generate a fresh `.xml` or `.fcpxml` reflecting updated durations or newly added shots.
