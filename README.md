# Open Cinema Skills

Vendor-neutral, MIT-licensed **Agent Skills** for directing, prompting, rendering, and assembling multi-minute films and simulated-gameplay game trailers using **MiniMax H3** (or any OpenAI-compatible `/v1/videos` endpoint) plus local `ffmpeg`.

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

## Skills Included

| Skill | Path | Purpose |
|---|---|---|
| **Film Director** | [`skills/film-director/SKILL.md`](skills/film-director/SKILL.md) | Story bible, multi-act pacing, Walter Murch editing rules, trailer beat sheets, and hard ratio enforcement (e.g., `>= 66.7%` simulated gameplay). |
| **Cinematography** | [`skills/cinematography/SKILL.md`](skills/cinematography/SKILL.md) | Camera optics, lenses, lighting, 30+ DoP camera movement recipes, and dual-grammar switching between **elevated 3/4 isometric gameplay-cam** and **35mm cinematic cutscenes**. |
| **MiniMax H3 Prompter** | [`skills/minimax-h3-prompter/SKILL.md`](skills/minimax-h3-prompter/SKILL.md) | Exact MiniMax H3 schema compiler (`T2VA`, `I2VA`, `FL2VA`, `L2VA`, and 6-section `Full-Reference`), shot budgets `M(D)/P(D)`, dialogue word budgets, `<d>[Lang] ...</d>` speaker IDs, and sound/music layers. |
| **Character Continuity** | [`skills/character-continuity/SKILL.md`](skills/character-continuity/SKILL.md) | LoRA-free character, prop, and environment reference-sheet registry (open alternative to proprietary identity locks). |
| **Trailer Assembly** | [`skills/trailer-assembly/SKILL.md`](skills/trailer-assembly/SKILL.md) | Manifest validation, resumable async batch rendering against any OpenAI-compatible `/v1/videos` API, shot QC contact sheets, optional simulated-gameplay HUD overlays, and `ffmpeg` master assembly. |

---

## Quick Start

### 1. Configure your video endpoint
Copy `.env.example` to `.env` (or export environment variables):

```bash
export VIDEO_API_BASE_URL="https://your-provider.example/v1"
export VIDEO_API_KEY="sk-..."
export VIDEO_MODEL="minimax-h3"
```

### 2. Validate a production manifest (offline)
```bash
python scripts/validate_manifest.py path/to/manifest.json
```
Checks exact total runtime, gameplay-vs-cinematic share, MiniMax H3 prompt invariants (`small`/`large` amplitude, `slow`/`fast` speed, `M(D)`/`P(D)` shot budgets, `<= 2.5 words/sec` dialogue ceilings), and verifies every referenced anchor image exists on disk.

### 3. Dry-run or render clips (resumable)
```bash
# Preview every API payload without spending credits
python scripts/render_pipeline.py path/to/manifest.json --dry-run

# Render a 2-clip pilot first
python scripts/render_pipeline.py path/to/manifest.json --shots s01,s02

# Render the full manifest (automatically skips already-completed clips)
python scripts/render_pipeline.py path/to/manifest.json
```

### 4. Assemble the final master with `ffmpeg`
```bash
python scripts/assemble_trailer.py path/to/manifest.json --output path/to/final-trailer.mp4 --contact-sheet
```
Normalizes resolution/FPS, renders programmatic title cards and optional simulated-gameplay HUD overlays onto gameplay clips, applies audio loudness normalization (`loudnorm`), concatenates the master MP4, and emits a contact-sheet JPG for director QC.

### 5. Run the offline smoke test
```bash
python scripts/smoke_test.py
```
Generates synthetic test clips with `ffmpeg`, validates a sample manifest, runs the full `assemble_trailer.py` pipeline (with HUD overlay + title card + audio norm + contact sheet), and verifies the output MP4 duration and streams.

---

## Upstream Inspiration & Attribution

This repository synthesizes open community filmmaking and prompting craft from:
- MiniMax H3 official prompt writing guides (`VIDEO_PROMPT_WRITING_GUIDE_base_en.md` / `ref_en.md`)
- Open agent-skill patterns from `fal-ai-community/skills` (MIT), `Square-Zero-Labs/video-prompting-skill` (Apache-2.0), `smixs/visual-skills` (CC-BY-4.0), `AustinZ21/cinematic-skills` (MIT), and `mojomast/open-higgsfield-skills`.
