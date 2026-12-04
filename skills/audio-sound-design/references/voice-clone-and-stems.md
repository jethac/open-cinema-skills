# Voice Cloning, Foley Prompting & Multi-Stem NLE Reference

Detailed engineering specifications for `scripts/audio_studio.py` and the bundled ComfyUI workflows (`f5_tts_voice_clone.json` and `mmaudio_video_foley.json`).

---

## 1. Voice Reference Recording Specs (`clone-voice`)

Zero-shot flow-matching models (`F5-TTS` / `Chatterbox`) mirror every acoustic artifact in the reference sample—room echo, mouth clicks, hum, and EQ tilt all transfer to the synthesized voice.

| Parameter | Target Spec | Warning Threshold | Why It Matters |
| :--- | :--- | :--- | :--- |
| **Duration** | `10–30 s` continuous speech | `< 5 s` or `> 60 s` | `< 5 s` starves timbre/prosody context; `> 60 s` risks memory bloat or pacing drift |
| **Loudness / RMS** | `-18 dBFS` RMS (`-3 dBFS` peak ceiling) | Clipping (`>= -0.5 dBFS`) | Prevents harmonic distortion and keeps breath noise low |
| **Sample Rate & Format** | `24 kHz – 48 kHz`, mono or stereo PCM `.wav` | `< 16 kHz` | Preserves sibilants (`s`, `f`, `t`) for crisp vocal articulation |
| **Room Acoustics** | Dry booth / close dynamic or condenser mic | Heavy slapback or hall reverb | Reverb baked into reference turns every cloned line cavernous |
| **Transcript (`--ref-text`)** | Exact word-for-word punctuation match | Mismatched or missing words | Forced alignment needs accurate punctuation for natural breath phrasing |

### Pre-Cleaning a Noisy Reference Clip with `ffmpeg`
```bash
ffmpeg -y -i raw_voice.mp3 \
  -af "highpass=f=80,afftdn=nf=-25,loudnorm=I=-18:TP=-2.0:LRA=5" \
  -ar 48000 -ac 1 -c:a pcm_s24le narrator_ref_clean.wav
```

### ComfyUI Node Pack Requirements (`f5_tts_voice_clone.json`)
- Custom node pack: `ComfyUI-F5-TTS` (`F5TTSAudio`), plus built-in `LoadAudio` and `SaveAudio`.
- Overridable nodes via `comfy_runner.py` or `audio_studio.py`:
  - Node `1` (`LoadAudio`): `audio`
  - Node `2` (`F5TTSAudio`): `sample_text`, `speech`, `speed`, `seed`, `model`, `vocoder`
  - Node `3` (`SaveAudio`): `filename_prefix`

---

## 2. Video-to-SFX Foley Prompting (`foley`)

`MMAudio` conditions on both visual frames (`CLIP` + `Synchformer` temporal alignment) and your text prompt. Write prompts as **physical sound physics**, not poetic prose.

### Prompt Formula: `[Material + Action] + [Perspective / Distance] + [Acoustic Ambience]`
- **Physical source & surface:** Specify what hits or rubs what (`heavy rubber-soled boots stepping onto wet asphalt`, `brass latch clicking shut on heavy oak door`, `ceramic mug sliding across a rough slate counter`).
- **Perspective & distance:** Anchor microphone placement (`close-mic foley perspective`, `mid-room distance`, `distant exterior`).
- **Ambience bed:** Ground the air around the action (`subtle cold wind through dry reeds`, `low fluorescent room hum`, `light rain pattering on corrugated tin`).
- **Negative prompt hygiene:** Keep `music, speech, singing, muffled, distorted, static noise` in `--negative-prompt` so the foley stem never collides with dialogue or underscore.

### ComfyUI Node Pack Requirements (`mmaudio_video_foley.json`)
- Custom node packs: `ComfyUI-VideoHelperSuite` (`VHS_LoadVideo`, `VHS_VideoCombine`) and `ComfyUI-MMAudio` (`MMAudioModelLoader`, `MMAudioFeatureUtilsLoader`, `MMAudioSampler`), plus built-in `SaveAudio`.
- `audio_studio.py foley` probes `--video` via `ffprobe` to lock `MMAudioSampler.duration` and `VHS_VideoCombine.frame_rate` to the exact source clip timing.

---

## 3. Dialogue-First Mixing & Sidechain Ducking (`mix-stems`)

When dialogue, foley, and music compete in the `1 kHz – 4 kHz` presence band, dialogue loses intelligibility. `audio_studio.py mix-stems` enforces a strict hierarchy:

| Stem | Target Integrated Level | Processing Chain | Role in Mix |
| :--- | :--- | :--- | :--- |
| `stems/dialogue.wav` | `-16 LUFS` (`TP -1.5 dBTP`) | `highpass=f=80`, `loudnorm=I=-16:TP=-1.5:LRA=7` | Foreground anchor; drives music ducking sidechain |
| `stems/sfx.wav` | `-20 LUFS` (`TP -2.0 dBTP`) | `loudnorm=I=-20:TP=-2.0:LRA=11` | Tactile physical punctuation (`-4 dB` under dialogue) |
| `stems/music.wav` | `-20 LUFS` (ducked `-6` to `-10 dB` under speech) | `loudnorm` -> `sidechaincompress` keyed by `dialogue.wav` | Emotional bed that yields automatically when voices enter |
| `master_mix.wav` | `--target-lufs` (default `-14.0 LUFS`) | `amix=inputs=N:duration=longest:normalize=0` -> `loudnorm` | Web/streaming broadcast master (`-1.5 dBTP` ceiling) |

### Sidechain Compression Parameters
`audio_studio.py` applies:
```text
sidechaincompress=threshold=0.04:ratio=3.0:attack=20:release=350:knee=4:detection=rms
```
- **Fast attack (`20 ms`)**: Catches consonant transients cleanly before the first word masks behind underscore.
- **Smooth release (`350 ms`)**: Lets music swell back naturally during natural breath pauses without choppy pumping.
- **Duration safety**: The dialogue sidechain feed is padded (`apad`) and trimmed to the music duration so shorter speech lines never truncate longer music beds.

---

## 4. Multi-Stem NLE Handoff (`.otio`, Resolve Fairlight & Kdenlive)

Every `mix-stems` run writes `stems_manifest.json` alongside `48 kHz / 24-bit` (`pcm_s24le`) broadcast WAVs:

1. **DaVinci Resolve (Fairlight):**
   - Import the `stems/` folder into a dedicated `Audio_Stems` bin alongside `master_mix.wav`.
   - Map `dialogue.wav` -> `A1 (Dialogue)`, `sfx.wav` -> `A2 (SFX/Foley)`, and `music.wav` -> `A3 (Music)`.
   - Assign Fairlight Bus assignments (`Dialogue Bus`, `M&E Bus`) for instant **M&E (Music & Effects)** international dubbing exports simply by muting `A1`.
2. **Kdenlive:**
   - Drop `stems/dialogue.wav`, `stems/sfx.wav`, and `stems/music.wav` onto `A1`, `A2`, `A3` aligned to frame `0` (matching timelines exported by `scripts/kdenlive_bridge.py`).
   - All stems share identical `48000 Hz` stereo framing, preventing sample-rate drift against `23.976 / 24 / 30 fps` video tracks.
3. **OpenTimelineIO (`.otio`):**
   - Pair `master_mix.wav` or individual `stems/*.wav` references from `stems_manifest.json` with `scripts/export_otio.py` timelines when handing off rough cuts or final conforms across Resolve, Premiere Pro, and Final Cut Pro.
