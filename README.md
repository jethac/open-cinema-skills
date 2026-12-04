# Open Cinema Skills

Vendor-neutral, MIT-licensed **Agent Skills** for directing, still-anchoring, prompting, rendering, QC-ing, subtitling, and mastering multi-minute films and simulated-gameplay game trailers using **MiniMax H3** (or any OpenAI-compatible `/v1/videos` & `/v1/images` endpoint) plus local `ffmpeg`.

Built as a clean, open alternative to locked-in commercial AI video platforms — zero vendor lock-in, zero platform branding, stdlib-only Python tooling, and strict cinematography + prompt invariants.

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

## Skills Included (10)

| Stage | Skill | Path | Purpose |
|---|---|---|---|
| **Pre-Prod** | **Film Director** | [`skills/film-director/SKILL.md`](skills/film-director/SKILL.md) | Story bible, multi-act pacing, Walter Murch editing rules, trailer beat sheets, and hard ratio enforcement (e.g., `>= 66.7%` simulated gameplay). |
| **Pre-Prod** | **Keyframe Stills** | [`skills/keyframe-stills/SKILL.md`](skills/keyframe-stills/SKILL.md) | Idea -> in-scene hero plate generation before `I2VA`/`FL2VA` (with baseline JPEG header normalization and in-scene continuity craft). |
| **Pre-Prod** | **Character Continuity** | [`skills/character-continuity/SKILL.md`](skills/character-continuity/SKILL.md) | LoRA-free character, prop, and environment reference-sheet registry + last-frame chaining. |
| **Directing** | **Cinematography** | [`skills/cinematography/SKILL.md`](skills/cinematography/SKILL.md) | Camera optics, lenses, lighting, 30+ DoP moves, VFX & `FL2VA` morph transitions, and dual grammar (unbroken isometric gameplay-cam vs. 35mm cutscenes). |
| **Directing** | **Acting & Performance** | [`skills/acting-and-performance/SKILL.md`](skills/acting-and-performance/SKILL.md) | FACS-inspired micro-expressions, gaze shifts, subtext, physical business, and video/audio performance transfer. |
| **Prompting** | **MiniMax H3 Prompter** | [`skills/minimax-h3-prompter/SKILL.md`](skills/minimax-h3-prompter/SKILL.md) | Exact MiniMax H3 schema compiler (`T2VA`, `I2VA`, `FL2VA`, `L2VA`, 6-section `Full-Reference`), shot budgets `M(D)/P(D)`, dialogue ceilings, and audio/music layers. |
| **QA** | **Shot QC** | [`skills/shot-qc/SKILL.md`](skills/shot-qc/SKILL.md) | Automated duration, black-frame, freeze-frame, and silence checks + labeled 3-frame strips + targeted re-roll commands. |
| **Post-Prod** | **Subtitles & Captions** | [`skills/subtitles-and-captions/SKILL.md`](skills/subtitles-and-captions/SKILL.md) | Auto-extract timed `.srt` files from `<d>[Lang] ...</d>` manifest dialogue, style presets, and `ffmpeg` caption burn-in. |
| **Post-Prod** | **Trailer Assembly** | [`skills/trailer-assembly/SKILL.md`](skills/trailer-assembly/SKILL.md) | Resumable concurrent batch rendering (images/videos/audio refs), HUD overlays, audio crossfades, 1080p/4K upscaling, LUT/grain, `9:16` vertical cuts, and contact sheets. |
| **Packaging** | **Thumbnail & Key Art** | [`skills/thumbnail-keyart/SKILL.md`](skills/thumbnail-keyart/SKILL.md) | Steam capsules, `16:9` YouTube thumbnails, and `9:16` vertical covers with typography-safe zones and `ffmpeg` text baking. |

---

## End-to-End Quick Start

### 1. Configure your endpoints
Copy `.env.example` to `.env` (or export environment variables):

```bash
export VIDEO_API_BASE_URL="https://your-provider.example/v1"
export VIDEO_API_KEY="your-key"
export VIDEO_MODEL="minimax-h3"

# Optional: for pre-production hero plates
export IMAGE_API_BASE_URL="https://your-provider.example/v1"
export IMAGE_API_KEY="your-key"
export IMAGE_MODEL="gpt-image-1"
```

### 2. Generate in-scene hero plates (optional)
```bash
python scripts/generate_stills.py --stills-manifest path/to/stills.json --dry-run
python scripts/generate_stills.py --stills-manifest path/to/stills.json
```

### 3. Validate your production manifest (offline)
```bash
python scripts/validate_manifest.py path/to/manifest.json
```
Checks exact total runtime, gameplay-vs-cinematic share, MiniMax H3 prompt invariants (`small`/`large` amplitude, `slow`/`fast` speed, `M(D)`/`P(D)` shot budgets, `<= 2.5 words/sec` dialogue ceilings), multimodal visual-anchor rules, and verifies every referenced asset exists on disk.

### 4. Pilot & batch-render clips (concurrent + resumable)
```bash
# Preview every API payload without spending credits
python scripts/render_pipeline.py path/to/manifest.json --dry-run

# Render a 2-3 clip pilot first
python scripts/render_pipeline.py path/to/manifest.json --shots s01,s03,s10

# Render the full manifest (automatically skips completed clips & retries HTTP 429/5xx)
python scripts/render_pipeline.py path/to/manifest.json --concurrency 2
```

### 5. Run automated Shot QC before mastering
```bash
python scripts/qc_clips.py path/to/manifest.json
```
Checks duration drift, black frames, frozen frames, and silent audio, generates 3-frame start/mid/end strips per clip, writes `qc_report.json`, and outputs a ready-to-paste re-roll command for any flagged shots.

### 6. Assemble master MP4 (+ captions, upscale, or 9:16 vertical cut)
```bash
# Standard 16:9 master + auto SRT + burned captions + 1080p upscale + contact sheet
python scripts/assemble_trailer.py path/to/manifest.json \
  --output path/to/final-trailer.mp4 \
  --crossfade-audio 0.15 \
  --auto-subtitles --burn-subtitles \
  --upscale 1080p \
  --contact-sheet

# 9:16 (1080x1920) vertical social cut
python scripts/assemble_trailer.py path/to/manifest.json \
  --output path/to/final-vertical.mp4 \
  --vertical --auto-subtitles --burn-subtitles
```

### 7. Run the full offline smoke test
```bash
python scripts/smoke_test.py
```
Exercises all 6 scripts (`generate_stills.py`, `validate_manifest.py`, `render_pipeline.py`, `qc_clips.py`, `extract_subtitles.py`, and `assemble_trailer.py` in both 16:9 + 1080p/subtitles and 9:16 vertical modes) completely offline using synthetic `ffmpeg` media.

---

## Upstream Inspiration & Attribution

This repository synthesizes open community filmmaking and prompting craft from:
- MiniMax H3 official prompt writing guides (`VIDEO_PROMPT_WRITING_GUIDE_base_en.md` / `ref_en.md`)
- Open agent-skill patterns from `fal-ai-community/skills` (MIT), `Square-Zero-Labs/video-prompting-skill` (Apache-2.0), `smixs/visual-skills` (CC-BY-4.0), `AustinZ21/cinematic-skills` (MIT), and `mojomast/open-higgsfield-skills`.
