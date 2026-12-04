---
name: faceless-video
description: "Create a finished narrated faceless explainer, documentary, illustrated picture story, or children's music video, or edit a previously created faceless video using vendor-neutral OpenAI-compatible APIs and local ffmpeg/Python assembly."
---

# Faceless Video

Create one finished narrated video with a consistent visual style, timed voiceover, and optional captions or music bed. For an illustrated explainer use deliberate, diagram-led scenes; for a story or documentary adapt the pacing and visuals to the brief. Do not treat an explainer as a request for rapid cuts. Preserve choices and assets supplied by the user.

## 1. Mode Selection

Choose the requested mode before generating:
- **Illustrated explainer:** [references/production.md](references/production.md)
- **Fast-cut channel motion (documentary / story / education):** [references/channel-motion.md](references/channel-motion.md)
- **Stills & narrated picture story:** [references/picture-story.md](references/picture-story.md)
- **Sung children's music video:** [references/song.md](references/song.md) (a request for background music alone is not a song request)
- **Talking characters (alternating narration + dialogue):** [references/talking-characters.md](references/talking-characters.md)
- **Presenter overlay (explicitly authorized photo):** [references/presenter.md](references/presenter.md) alongside the motion workflow (never infer a presenter from an incidental photo)
- **Edit a previously generated video:** [references/editing.md](references/editing.md)

When the brief supplies `animation_mode`, treat `fully_animated` as motion and `scene_based` as stills without asking again. Preserve the production mode when continuing or editing an existing video.

## 2. Pre-Flight Checks & Local Tooling

Resolve missing topic, approximate duration, aspect ratio, language, visual style, voice, music, and subtitle choices before spending credits. Honor the requested duration; never silently round it up. Keep all work in a persistent session working directory, not inside the skill directory.

Verify local dependencies and endpoints before generation:
- `ffmpeg`, `ffprobe`, `python3`, `bash`, and `awk`
- **Narration (`POST /v1/audio/speech`):** `scripts/generate_tts.py` configured via `TTS_API_BASE_URL`, `TTS_API_KEY`, `TTS_MODEL` (default `tts-1`), and `TTS_VOICE` (default `alloy`)
- **Keyframes & Slides (`POST /v1/images/generations`):** `scripts/generate_stills.py` configured via `IMAGE_API_BASE_URL`, `IMAGE_API_KEY`, `IMAGE_MODEL`
- **Video Blocks (`POST /v1/videos`):** `scripts/render_pipeline.py` configured via `VIDEO_API_BASE_URL`, `VIDEO_API_KEY`, `VIDEO_MODEL`

If any required stage, endpoint, dependency, or requested feature (such as `faster_whisper` + local transcription model for [references/captions.md](references/captions.md)) is unavailable, explain and stop before paid work.

## 3. Core Production Loop

1. **Plan & Validate Script:**
   - Read [references/creative.md](references/creative.md) for visual identity, asset rosters, and long-form planning; [references/styles.md](references/styles.md) for style guidance; and [references/prompts.md](references/prompts.md) when writing the scene plan.
   - For channel-motion runs, validate `script.json` with `skills/faceless-video/scripts/validate_motion_script.py` before generating assets.
2. **Generate & Gate Narration First:**
   - Generate voiceover takes with `scripts/generate_tts.py` (single `--text`/`--output` or batch `--tts-manifest`, supporting `--dry-run`).
   - Verify timing with `skills/faceless-video/scripts/check_voice.sh` (explainers) or `skills/faceless-video/scripts/measure_narration_takes.py` (channel motion). Rewrite and regenerate failing lines; never speed up speech.
3. **Generate Stills & Video Blocks:**
   - Generate style/character/scene plates with `scripts/generate_stills.py`.
   - Render motion blocks with `scripts/render_pipeline.py` (supports `--dry-run` and resumes from existing verified clips).
4. **Assemble & Master:**
   - Assemble ordered video/audio pairs with `skills/faceless-video/scripts/assemble_blocks.sh` (explainers), `skills/faceless-video/scripts/assemble_final.sh` (channel motion / songs), `skills/faceless-video/scripts/assemble_slides.sh` (picture stories), or `skills/faceless-video/scripts/assemble_partial_edit.sh` (edits).
   - If captions are requested, align and burn them following [references/captions.md](references/captions.md) using `skills/faceless-video/scripts/audio_to_captions.py` and `skills/faceless-video/scripts/burn_captions.sh`.

## 4. Reference & Script Index

- **References:** `captions.md`, `channel-motion.md`, `creative.md`, `editing.md`, `picture-story.md`, `presenter.md`, `production.md`, `prompts.md`, `song.md`, `styles.md`, `talking-characters.md`
- **Local Scripts (`skills/faceless-video/scripts/`):** `validate_motion_script.py`, `validate_song_prompt.py`, `measure_narration_takes.py`, `build_scene_timeline.py`, `bind_scene_frame_results.py`, `audio_to_captions.py`, `check_voice.sh`, `speech_metrics.sh`, `trim_static_head.sh`, `presenter_composite.sh`, `assemble_blocks.sh`, `assemble_final.sh`, `assemble_slides.sh`, `assemble_partial_edit.sh`, `burn_captions.sh`
