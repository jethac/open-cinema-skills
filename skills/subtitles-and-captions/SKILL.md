---
name: subtitles-and-captions
description: "Extract timed UTF-8 SRT subtitles from MiniMax H3 <d>[Lang] ...</d> manifest dialogue, wrap lines for broadcast legibility, burn styled captions into 16:9 trailers, devlogs, or 9:16 vertical cuts via ffmpeg, and optionally refine timing with local Whisper ASR."
---

# Subtitles and Captions

Generate deterministic, timeline-accurate `.srt` subtitles directly from `manifest.json` scripts and burn clean cinema-grade captions into assembled `16:9` or `9:16` renders using stdlib-only Python and `ffmpeg`.

Read [caption-styles.md](references/caption-styles.md) for safe-zone margins, line-length/reading-speed rules, and copy-paste `ffmpeg` `force_style` presets.

## 1. Extract Timed SRT From `manifest.json`

Every MiniMax H3 spoken line is already tagged in the manifest as `<d>[Lang] exact words.</d>` inside `[Shot k]` beats (`[Shot 2] At 00:05.500, ...`).

```bash
python scripts/extract_subtitles.py <path/to/manifest.json> \
  --output <path/to/subtitles.srt> \
  --max-chars 42
```

How `extract_subtitles.py` computes cue timing:
- Walks `shots` in exact playback order, accumulating `t_offset` across `gameplay`, `cinematic`, and `title_card` clips.
- Splits each prompt on `[Shot k]` and `[Shot k] At MM:SS.mmm` boundaries so cues never bleed across an internal cut.
- Bounds start/end timestamps strictly inside each beat span, estimating duration from word count (`~2.5 words/sec`) with small lead-in/tail padding.
- Strips `[Lang]` tags and wraps lines cleanly at `<= max_chars` (default `42`) with balanced two-line breaks.

## 2. Integrated Post-Production Assembly (`assemble_trailer.py`)

Generate and/or burn subtitles directly during master assembly:

```bash
# Emit <output>.srt alongside a polished 1080p master
python scripts/assemble_trailer.py <path/to/manifest.json> \
  --output renders/trailer-1080p.mp4 \
  --upscale 1080p \
  --crossfade-audio 0.2 \
  --film-grain \
  --auto-subtitles

# Burn subtitles into a 9:16 vertical social cut
python scripts/assemble_trailer.py <path/to/manifest.json> \
  --output renders/social-vertical.mp4 \
  --vertical \
  --crossfade-audio 0.2 \
  --auto-subtitles \
  --burn-subtitles
```

Useful post-production flags on `assemble_trailer.py`:
- `--auto-subtitles`: Writes `<output>.srt` from `manifest.json`.
- `--burn-subtitles`: Burns `<output>.srt` into the master MP4 (auto-extracts from `manifest.json` if `<output>.srt` does not already exist, or uses your edited `.srt` if present).
- `--crossfade-audio <sec>`: Applies smooth half-sine boundary fades without shifting video/audio sync.
- `--upscale <none|1080p|4k>`: Lanczos scaling + subtle `unsharp` before HUD/subtitle rendering.
- `--lut <path.cube>` & `--film-grain`: Applies 3D LUT color grading and subtle cinema grain to video clips.
- `--vertical`: Exports a `9:16` (`1080x1920`) center-cropped social cut with wrapped title cards and safe-zone HUD geometry.

## 3. Standalone Burn-In (Custom `.srt` & Windows Path Escaping)

When burning a standalone `.srt` directly with `ffmpeg`, escape backslashes and Windows drive colons (`D:` -> `D\:`) inside the `subtitles=` filter:

```bash
ffmpeg -y -i master.mp4 \
  -vf "subtitles='D\:/path/to/subtitles.srt':force_style='FontName=Arial,FontSize=17,PrimaryColour=&H00F3EFE4,OutlineColour=&H00090D0F,BackColour=&H64000000,BorderStyle=1,Outline=2,Shadow=1,MarginV=24,MarginL=36,MarginR=36,Alignment=2'" \
  -c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p \
  -c:a copy \
  master-subbed.mp4
```

Always burn captions **after** concatenation so timeline offsets match the final cut, and run at final target resolution (`1080p`, `4K`, or `1080x1920`) so glyph edges stay razor-sharp.

## 4. Optional Local Whisper ASR Pairing

Manifest extraction gives exact spelling immediately (zero ASR typos on proper nouns, technical terms, or HUD callouts). Pair it with local **Whisper** ASR when you need:
- **Sample-accurate voice onset alignment** on dramatic pauses inside a long 10–15s shot.
- **Unscripted devlog or narrator commentary** recorded outside `<d>` tags.

Recommended local workflow:
1. Extract a clean mono 16 kHz WAV from the assembled master:
   ```bash
   ffmpeg -y -i renders/trailer-master.mp4 -vn -ac 1 -ar 16000 renders/master-16k.wav
   ```
2. Transcribe locally with `whisper.cpp` (`whisper-cli -m ggml-base.en.bin -osrt -f renders/master-16k.wav`) or a local Whisper-enabled `ffmpeg` build (`-af whisper=...`) to inspect exact spoken onset timestamps.
3. Reconcile timing against the script-accurate wording in `<output>.srt` (keeping manifest spelling for character names and lore terms), then run:
   ```bash
   python scripts/assemble_trailer.py <path/to/manifest.json> \
     --output renders/trailer-master.mp4 \
     --burn-subtitles
   ```
   Because `<output>.srt` already exists, `--burn-subtitles` preserves your hand-timed or Whisper-aligned cues.
