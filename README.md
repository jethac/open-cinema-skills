# Open Cinema Skills

Vendor-neutral, MIT-licensed **Agent Skills** for directing, still-anchoring, identity-LoRA training, prompting, rendering, QC-ing, ComfyUI post-processing, subtitling, and mastering multi-minute films, narrated explainers, and simulated-gameplay game trailers — using **MiniMax H3** (or any OpenAI-compatible `/v1/videos`, `/v1/images`, `/v1/audio/speech` API), **local GPUs / unified-memory workstations** (16 GB VRAM, 128 GB DGX Spark, 128 GB Strix Halo), and **local `ffmpeg`**.

> Looking for brandkits, commercial product photography, e-commerce marketplace cards, seamless PBR/GLB 3D asset tooling, and Cloudflare Workers full-stack web skills? See the companion repo **[`jethac/open-studio-skills`](https://github.com/jethac/open-studio-skills)**.

---

## Install

```bash
# Cross-agent (Claude Code, Codex, Cursor, Antigravity, OpenCode)
npx skills add jethac/open-cinema-skills

# Or via GitHub CLI (v2.90+)
gh skill install jethac/open-cinema-skills

# Or clone directly
git clone https://github.com/jethac/open-cinema-skills.git
```

---

## Skills Included (22)

| Stage | Skill | Path | Purpose |
|---|---|---|---|
| **Pre-Prod** | **Film Director** | [`skills/film-director/SKILL.md`](skills/film-director/SKILL.md) | Story bible, multi-act pacing, Walter Murch editing rules, trailer beat sheets, and hard ratio enforcement (`>= 66.7%` simulated gameplay). |
| **Pre-Prod** | **Storyboard Studio** | [`skills/storyboard-studio/SKILL.md`](skills/storyboard-studio/SKILL.md) | Script-to-manifest scaffolding (`build_storyboard.py`), 8-spoke Emotion Wheel, virtual camera/lens/$f$-stop optics, and printable HTML/PDF beat boards. |
| **Studio UI** | **Open Cinema Studio UI** | [`skills/cinema-studio-ui/SKILL.md`](skills/cinema-studio-ui/SKILL.md) | Local browser NLE (`studio_server.py` + `ui/studio/`): live `<video>` monitor, `V1`/`A1`/`S1` timeline, `Ctrl+J` Playhead Composer with Cloud vs. Local GPU cost pill, Storyboard Emotion Wheel + **Angles 2.0 3D gizmo**, Editing Room **Draw-to-Edit** brush/SAM2 mask canvas, 5-format NLE export menu, and Shot QC/Diff. |
| **Pre-Prod** | **Keyframe Stills** | [`skills/keyframe-stills/SKILL.md`](skills/keyframe-stills/SKILL.md) | Idea -> in-scene hero plate generation before `I2VA`/`FL2VA` with baseline JPEG header normalization. |
| **Pre-Prod** | **Character Continuity** | [`skills/character-continuity/SKILL.md`](skills/character-continuity/SKILL.md) | LoRA-free character/environment reference-sheet registry + last-frame chaining. |
| **Local GPU** | **LoRA Identity** | [`skills/lora-identity/SKILL.md`](skills/lora-identity/SKILL.md) | Open identity LoRA training (`prepare_lora_dataset.py` + `ai-toolkit` configs tuned for `16gb-vram`, `dgx-spark-128gb`, and `strix-halo-128gb`). |
| **Directing** | **Cinematography** | [`skills/cinematography/SKILL.md`](skills/cinematography/SKILL.md) | Camera optics, lenses, lighting, 30+ DoP moves, VFX & `FL2VA` morph recipes, and unbroken isometric gameplay-cam vs. 35mm cutscenes. |
| **Directing** | **Acting & Performance** | [`skills/acting-and-performance/SKILL.md`](skills/acting-and-performance/SKILL.md) | FACS micro-expressions, gaze shifts, subtext, physical business, and video/audio performance transfer. |
| **Prompting** | **MiniMax H3 Prompter** | [`skills/minimax-h3-prompter/SKILL.md`](skills/minimax-h3-prompter/SKILL.md) | Exact MiniMax H3 schema compiler (`T2VA`, `I2VA`, `FL2VA`, `L2VA`, 6-section `Full-Reference`), `M(D)/P(D)` shot budgets, dialogue ceilings, and audio layers. |
| **Avatar** | **Avatar & Lipsync** | [`skills/avatar-lipsync/SKILL.md`](skills/avatar-lipsync/SKILL.md) | Single-portrait talking presenters (`lipsync_pipeline.py`) across 6 formats (`vlog`, `podcast`, `reporter`, `car-talk`, `product-demo`, `game-npc`), 7 emotions, and native H3 / ComfyUI LatentSync & LivePortrait workflows. |
| **Performance** | **Motion Control & Recast** | [`skills/motion-control/SKILL.md`](skills/motion-control/SKILL.md) | Drive static hero plates from reference performance video (`motion_transfer.py drive`, MimicMotion/DWPose) and V2V character swapping (`recast`, Wan 2.2 VACE + Editing Room handoff). |
| **Audio** | **Audio & Sound Design** | [`skills/audio-sound-design/SKILL.md`](skills/audio-sound-design/SKILL.md) | Local F5-TTS zero-shot voice cloning, MMAudio video-to-synced-SFX foley, and `ffmpeg` multi-stem mixing with dialogue-driven music sidechain ducking & `-14 LUFS` mastering (`audio_studio.py`). |
| **Narrated** | **Faceless Video** | [`skills/faceless-video/SKILL.md`](skills/faceless-video/SKILL.md) | End-to-end narrated explainers, stories, documentaries, and presenter composites with 15 local `ffmpeg`/Python timeline & caption scripts + `generate_tts.py`. |
| **QA** | **Shot QC** | [`skills/shot-qc/SKILL.md`](skills/shot-qc/SKILL.md) | Automated duration, black-frame, freeze-frame, and silence checks + 3-frame strips + targeted re-roll commands. |
| **V2V Edit** | **Editing Room** | [`skills/editing-room/SKILL.md`](skills/editing-room/SKILL.md) | Auto scene-split footage (up to 10+ min), stack non-destructive per-shot V2V layers (`swap_person`, `change_angle`, `change_location`, `move_camera`, `relight`, `inpaint`, `upscale`, `reframe`), and reassemble frame-accurately. |
| **Local GPU** | **ComfyUI Post-Prod** | [`skills/comfy-postprod/SKILL.md`](skills/comfy-postprod/SKILL.md) | Stdlib `comfy_runner.py`, `angles_control.py`, and 6 verified API JSON workflows: SeedVR2 4K upscale, SAM2+ProPainter inpaint, IC-Light relight, **Angles 2.0 novel-view**, **PuLID face swap**, and **skin/detail restoration**. |
| **Motion GFX** | **VFX & Code-to-Motion** | [`skills/vfx-motion/SKILL.md`](skills/vfx-motion/SKILL.md) | Programmatic kinetic typography, animated lower thirds, HUD/telemetry callouts, and video compositing (`render_motion_gfx.py` via `ffmpeg` or HTML/CSS -> Playwright -> alpha video). |
| **Post-Prod** | **Subtitles & Captions** | [`skills/subtitles-and-captions/SKILL.md`](skills/subtitles-and-captions/SKILL.md) | Auto-extract timed `.srt` files from `<d>[Lang] ...</d>` manifest lines, style presets, and `ffmpeg` caption burn-in. |
| **Post-Prod** | **Trailer Assembly** | [`skills/trailer-assembly/SKILL.md`](skills/trailer-assembly/SKILL.md) | Resumable concurrent batch rendering (image/video/audio refs), HUD overlays, audio crossfades, 1080p/4K upscaling, LUT/grain, `9:16` vertical cuts, and contact sheets. |
| **NLE** | **NLE Interop (OTIO / FCPXML / Premiere / Resolve / Kdenlive)** | [`skills/nle-interop/SKILL.md`](skills/nle-interop/SKILL.md) | Pure-stdlib `export_otio.py` (`.otio`, Final Cut Pro `.fcpxml` v1.11, Premiere Pro `xmeml` `.xml`), live DaVinci Resolve playhead bridge (`resolve_bridge.py`), and native `.kdenlive` MLT XML (`kdenlive_bridge.py`). |
| **Packaging** | **Thumbnail & Key Art** | [`skills/thumbnail-keyart/SKILL.md`](skills/thumbnail-keyart/SKILL.md) | Steam capsules, `16:9` YouTube thumbnails, and `9:16` vertical covers with typography-safe zones and `ffmpeg` text baking. |
| **Platform** | **Local MCP Server** | [`skills/mcp-server/SKILL.md`](skills/mcp-server/SKILL.md) | Zero-dependency Python stdlib MCP server (`scripts/mcp_server.py`, stdio + Streamable HTTP) exposing 11 cinema tools and `skill://` resources to Claude Desktop, Cursor, Antigravity, Codex, and OpenCode at $0 overhead. |

---

## End-to-End Quick Start

### 1. Configure your endpoints
Copy `.env.example` to `.env` (or export environment variables):

```bash
export VIDEO_API_BASE_URL="https://your-provider.example/v1"
export VIDEO_API_KEY="your-key"
export VIDEO_MODEL="minimax-h3"

# Optional: stills, TTS narration, and local ComfyUI post-prod
export IMAGE_API_BASE_URL="https://your-provider.example/v1"
export IMAGE_API_KEY="your-key"
export TTS_API_BASE_URL="https://your-provider.example/v1"
export TTS_API_KEY="your-key"
export COMFYUI_URL="http://127.0.0.1:8188"
```

### 2. Pre-production stills & optional LoRA identity prep
```bash
python scripts/generate_stills.py --stills-manifest path/to/stills.json --dry-run
python skills/lora-identity/scripts/prepare_lora_dataset.py --input-dir photos/ --output-dir dataset/ --trigger mychar --profile dgx-spark-128gb --dry-run
```

### 3. Validate, render, QC & master
```bash
python scripts/validate_manifest.py path/to/manifest.json
python scripts/render_pipeline.py path/to/manifest.json --concurrency 2
python scripts/qc_clips.py path/to/manifest.json
python scripts/assemble_trailer.py path/to/manifest.json \
  --output path/to/final-trailer.mp4 \
  --crossfade-audio 0.15 --auto-subtitles --burn-subtitles --upscale 1080p --contact-sheet
```

### 4. Visual Studio UI, Storyboards, Pro NLE Bridges & Editing Room
```bash
# Launch Open Cinema Studio (local browser Timeline NLE + Ctrl+J + Storyboard + Editing Room)
python scripts/studio_server.py --manifest path/to/manifest.json --port 8765

# Generate printable HTML Storyboard Studio board (with Emotion Wheel & Virtual Optics)
python scripts/build_storyboard.py --manifest path/to/manifest.json --output path/to/storyboard.html

# Export editable .otio, Final Cut Pro .fcpxml, Premiere Pro .xml, or native .kdenlive
python scripts/export_otio.py path/to/manifest.json --output path/to/project.otio
python scripts/export_otio.py path/to/manifest.json --format fcpxml --output path/to/project.fcpxml
python scripts/export_otio.py path/to/manifest.json --format fcp7xml --output path/to/project.xml
python scripts/kdenlive_bridge.py --manifest path/to/manifest.json --output path/to/project.kdenlive
python scripts/resolve_bridge.py generate-at-playhead --prompt "Slow 35mm rain dolly push-in" --duration 6 --dry-run --mock

# Avatar Lipsync, Motion Control / Recast, Angles 2.0, Audio Foley/Voice Clone & VFX
python scripts/lipsync_pipeline.py --portrait presenter.png --script "Welcome back." --format vlog --dry-run
python scripts/motion_transfer.py recast --source-video clip.mp4 --target-character hero.png --emit-editing-room-layer --dry-run
python scripts/angles_control.py --image hero.png --preset three-quarter-right --backend comfy --dry-run
python scripts/audio_studio.py foley --video clip.mp4 --prompt "Steady rain on cedar roof" --output foley.wav --dry-run
python scripts/render_motion_gfx.py kinetic-title --headline "ACT ONE" --subtitle "THE VALLEY" --output title.mp4 --dry-run

# Local zero-dependency MCP server (stdio or Streamable HTTP)
python scripts/mcp_server.py --list-tools
python scripts/mcp_server.py --transport stdio

# Non-destructive shot-level V2V Editing Room on any existing footage
python scripts/editing_room.py split raw_cut.mp4 --out-dir edit_session
python scripts/editing_room.py add-layer edit_session/edit_session.json --shot shot_002 --op relight --prompt "Warm golden dusk" --backend comfy
python scripts/editing_room.py render edit_session/edit_session.json --dry-run
python scripts/editing_room.py reassemble edit_session/edit_session.json --output edited_master.mp4

# ComfyUI & TTS standalone runners
python scripts/comfy_runner.py --preflight
python scripts/generate_tts.py --text "Welcome to Cedar Valley." --output vo.mp3 --dry-run
```

### 5. Run the full offline smoke test
```bash
python scripts/smoke_test.py
```

---

## License & Notices

MIT License — see [`LICENSE`](LICENSE) and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
