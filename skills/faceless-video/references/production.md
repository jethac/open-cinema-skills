# Production workflow

1. For factual topics, research reliable sources and retain a short source list. For personal stories, use supplied facts. Plan one illustrated scene and one narration line per 10-second block; use a shorter final block when the requested duration is not a multiple of 10. Avoid cutting a sentence. For a final visual-only tail of at most three seconds, create silent audio and use `--last-visual-only`.
2. Create a style key using `scripts/generate_stills.py` (`POST /v1/images/generations`). Reuse the style and any selected character consistently. Preserve the user's chosen aspect ratio. Check a first rendered clip before submitting the rest; inspect each result for visual and identity drift.
3. Select one voice (`TTS_VOICE`) and keep it consistent across all blocks. For a full 10-second block, start with approximately 26–30 spoken words in one flowing line. Inspect the generated take and adjust its text for the selected voice and language. For a shorter final block, plan to its actual window. Generate each take with `scripts/generate_tts.py`:

```bash
python scripts/generate_tts.py --text "<spoken line>" --output voice01.wav --voice "$TTS_VOICE"
```

Before generating video, run `bash "$SKILL_DIR/scripts/check_voice.sh" voice01.wav 10` (use the actual shorter window for a short final block). Each spoken take must end within [window−2.0, window−0.2] seconds; rewrite and regenerate a failing line, never speed up the audio. Allow at most three attempts per line, then report the timing failure without claiming a completed result.
4. Generate a 10-second background video for each block with `scripts/render_pipeline.py` (`POST /v1/videos`) using the chosen aspect ratio and style reference (`first_frame` / `assets`). Generate speech separately and exclude spoken words from background prompts.
5. Download completed clips and voices to the working directory using ordered names such as `clip01.mp4` and `voice01.wav`. Confirm every file is nonempty and decodable. Assemble in order, for example:

```bash
bash "$SKILL_DIR/scripts/assemble_blocks.sh" --out final.mp4 \
  --last-seconds 5 clip01.mp4 voice01.wav clip02.mp4 voice02.wav
```

The example makes a 15-second video. Omit `--last-seconds` for full blocks. The script validates speech timing, duration, audio and decoding and writes an assembly receipt. For a requested music bed, supply an instrumental track via `--music`; omit it when music is declined. If a gate fails, correct the input and rerun; do not bypass it or return loose clips as a completed video. Review the final video and audio for content, sync, framing and visual continuity.
6. If captions were requested, follow `references/captions.md`, inspect their timing and legibility, then use the captioned file as the deliverable.
7. Deliver `final.mp4` (or `final_captioned.mp4`) and report actual duration, aspect, language, subtitle status and sources.

Resume from saved completed outputs (`scripts/render_pipeline.py` skips existing verified clips automatically); do not submit duplicate generations. Respect generation failures and refusals.
