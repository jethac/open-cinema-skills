---
name: audio-sound-design
description: "Local zero-shot voice cloning (ComfyUI F5-TTS or OpenAI-compatible /v1/audio/speech), video-to-synced-SFX foley generation (ComfyUI MMAudio), and broadcast-loudness multi-stem audio mixing with dialogue-driven music ducking via scripts/audio_studio.py."
---

# Audio & Sound Design Studio

Close the post-production sound loop locally with zero cloud lock-in using `scripts/audio_studio.py`:

1. **`clone-voice`**: Zero-shot voice cloning from a short dry reference recording (`10–30s`) via ComfyUI `F5TTSAudio` (`skills/audio-sound-design/workflows/f5_tts_voice_clone.json`) or an OpenAI-compatible `/v1/audio/speech` endpoint.
2. **`foley`**: Frame-synced video-to-SFX foley synthesis via ComfyUI `MMAudioSampler` (`skills/audio-sound-design/workflows/mmaudio_video_foley.json`), automatically matching your clip's probed duration and FPS.
3. **`mix-stems`**: 48 kHz / 24-bit stereo PCM stem normalization (`stems/dialogue.wav`, `stems/sfx.wav`, `stems/music.wav`), dialogue-first `sidechaincompress` music ducking (`-6 dB` to `-10 dB`), EBU R128 / ITU-R BS.1770 `loudnorm` mastering (`master_mix.wav`), optional video mux (`master_with_mix.mp4`), and NLE-ready `stems_manifest.json`.

Read [voice-clone-and-stems.md](references/voice-clone-and-stems.md) for reference recording specifications, MMAudio foley prompting formulas, sidechain compression tuning, and `.otio` / DaVinci Resolve Fairlight / Kdenlive multi-stem import workflows.

---

## 1. Zero-Shot Voice Cloning (`clone-voice`)

Record `10–30s` of clean, dry speech around `-18 dBFS` RMS with zero reverb or background music, then clone new dialogue takes:

```bash
# Dry-run inspection (ffprobe check + validated F5-TTS workflow JSON, zero network calls)
python scripts/audio_studio.py clone-voice \
  --ref-audio assets/voices/narrator_ref.wav \
  --ref-text "Exact transcript of the reference voice clip." \
  --text "The rain stopped just before dawn, leaving the neon alley silent." \
  --output audio/takes/line_01.wav \
  --dry-run

# Live ComfyUI F5-TTS generation (uses COMFYUI_URL, default http://127.0.0.1:8188)
python scripts/audio_studio.py clone-voice \
  --ref-audio assets/voices/narrator_ref.wav \
  --ref-text "Exact transcript of the reference voice clip." \
  --text "The rain stopped just before dawn, leaving the neon alley silent." \
  --speed 1.0 \
  --seed 42 \
  --output audio/takes/line_01.wav

# OpenAI-compatible /v1/audio/speech voice-reference endpoint
python scripts/audio_studio.py clone-voice \
  --backend api \
  --ref-audio assets/voices/narrator_ref.wav \
  --ref-text "Exact transcript of the reference voice clip." \
  --text "Line delivered through a local TTS server." \
  --output audio/takes/line_01.wav
```

---

## 2. Video-to-Synced-SFX Foley (`foley`)

Probe exact video duration and FPS with `ffprobe`, patch `mmaudio_video_foley.json`, and generate synchronized sound effects without musical bleed:

```bash
# Dry-run: probe video duration/FPS and inspect validated MMAudio graph
python scripts/audio_studio.py foley \
  --video renders/clips/s04.mp4 \
  --prompt "heavy leather boots crunching on wet gravel, close perspective, subtle distant city wind ambience" \
  --output audio/stems/s04_foley.wav \
  --dry-run

# Live ComfyUI MMAudio render (outputs synced WAV stem or muxed MP4 depending on --output extension)
python scripts/audio_studio.py foley \
  --video renders/clips/s04.mp4 \
  --prompt "heavy leather boots crunching on wet gravel, close perspective, subtle distant city wind ambience" \
  --negative-prompt "music, speech, singing, muffled, distorted, static noise" \
  --steps 25 \
  --cfg 4.5 \
  --seed 42 \
  --output audio/stems/s04_foley.wav
```

---

## 3. Multi-Stem Normalization & Dialogue-First Mixing (`mix-stems`)

Combine any subset of `--dialogue`, `--sfx`, and `--music` (1 to 3 stems) into NLE-ready 48 kHz 24-bit stereo WAV stems and a loudness-compliant master mix:

```bash
# Full 3-stem mix with automatic -6 to -10 dB sidechain music ducking + video mux
python scripts/audio_studio.py mix-stems \
  --dialogue audio/takes/line_01.wav \
  --sfx audio/stems/s04_foley.wav \
  --music audio/music/underscore.wav \
  --out-dir renders/audio_master \
  --target-lufs -14 \
  --duck-music \
  --mux-video renders/clips/s04.mp4

# 2-stem SFX + music mix (no dialogue ducking needed)
python scripts/audio_studio.py mix-stems \
  --sfx audio/stems/s04_foley.wav \
  --music audio/music/underscore.wav \
  --out-dir renders/audio_master \
  --no-duck-music
```

### Outputs Written to `--out-dir`
- `stems/dialogue.wav`, `stems/sfx.wav`, `stems/music.wav` — 48 kHz, 2-channel `pcm_s24le` normalized stems (`music.wav` pre-ducked when `--duck-music` and `--dialogue` are both active).
- `master_mix.wav` — Summed stereo master normalized to `--target-lufs` (default `-14.0 LUFS`, `-1.5 dBTP` true peak ceiling).
- `master_with_mix.mp4` — Muxed delivery MP4 when `--mux-video` is provided (stream-copied video + `256k` AAC audio).
- `stems_manifest.json` — Per-stem and master duration, sample rate, integrated LUFS, LRA, and true peak summary for NLE track import.

---

## 4. Production Guardrails

- **Always inspect reference clips first:** `clone-voice` warns when `--ref-audio` is `< 5s` or `> 60s` or `< 16 kHz`. Keep voice references between `10s` and `30s` with an accurate `--ref-text` transcript.
- **Keep foley dry of music and speech:** Always include `music, speech, singing` in `--negative-prompt` for `MMAudioSampler` so foley stays clean as an isolated SFX stem.
- **Preflight ComfyUI custom nodes:** Run `python scripts/comfy_runner.py --preflight --workflow skills/audio-sound-design/workflows/f5_tts_voice_clone.json` (or `mmaudio_video_foley.json`) before queuing batch jobs.
