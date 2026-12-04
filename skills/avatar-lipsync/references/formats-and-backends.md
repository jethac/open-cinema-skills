# Avatar & Lipsync Studio — Formats, Emotions, and Backends Reference

Detailed specification for `scripts/lipsync_pipeline.py` and the bundled ComfyUI workflows in `skills/avatar-lipsync/workflows/`.

---

## 1. Format Presets Reference

Each `--format` preset configures resolution, default aspect ratio, framing instructions, camera motion qualifiers, lighting mood, soundscape, and LivePortrait motion gain:

| Preset | Aspect | Resolution | Camera Motion | LivePortrait `delta_multiplier` | Lighting & Acoustic Design |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `vlog` | `9:16` | `768x1344` | Handheld micro-sway (`small` amplitude, `slow` speed) | `1.10` | Bright natural window key + crisp eye catchlights; intimate close-mic room tone |
| `podcast` | `16:9` | `1280x720` | Locked cinema tripod, shallow DoF | `0.95` | Warm tungsten key + cool rim against acoustic panels; deadened booth proximity audio |
| `reporter` | `16:9` | `1280x720` | Locked ENG tripod, deep focus | `0.85` | Balanced neutral daylight key + ambient contrast; controlled exterior broadcast mic |
| `car-talk` | `9:16` | `768x1344` | Dashboard mount vibration (`small` amplitude, `slow` speed) | `1.00` | Moving dappled window light + dash bounce fill; cabin road hum & HVAC air |
| `product-demo` | `16:9` | `1280x720` | Controlled push-in (`small` amplitude, `slow` speed) | `1.05` | High-key softbox studio + clean rim; crisp lavalier audio + light synth underscore |
| `game-npc` | `16:9` | `1280x720` | Locked dialogue cam with slow breath drift | `1.15` | Dramatic 3-point key/rim matching scene lore; spatial voice reverb + subtle drone |

---

## 2. Emotion & WPM Calculation

`lipsync_pipeline.py` estimates spoken clip duration using:

```text
effective_wpm = 150.0 * emotion.wpm_multiplier
speech_only_sec = (word_count / effective_wpm) * 60.0
estimated_total_sec = max(4.0, speech_only_sec + 1.5)
```

| `--emotion` | `wpm_multiplier` | Effective WPM | `tts_speed` | LatentSync `lips_expression` | LivePortrait `expression_multiplier` |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `neutral` | `1.00` | `150.0` | `1.00` | `1.40` | `1.00` |
| `excited` | `1.12` | `168.0` | `1.08` | `1.75` | `1.20` |
| `warm` | `0.95` | `142.5` | `0.96` | `1.50` | `1.05` |
| `serious` | `0.90` | `135.0` | `0.94` | `1.35` | `0.90` |
| `skeptical` | `0.92` | `138.0` | `0.95` | `1.40` | `1.05` |
| `urgent` | `1.15` | `172.5` | `1.10` | `1.70` | `1.15` |
| `whisper` | `0.82` | `123.0` | `0.88` | `1.15` | `0.80` |

---

## 3. ComfyUI Workflows & Custom Node Packs

### A. `workflows/latentsync_lipsync.json`
Required custom node packs in `ComfyUI/custom_nodes/`:
- `ComfyUI-LatentSyncWrapper` (`LatentSyncNode`, `VideoLengthAdjuster`)
- `ComfyUI-VideoHelperSuite` (`VHS_VideoCombine`)
- Core ComfyUI nodes (`LoadImage`, `LoadAudio`, `ImageScale`, `RepeatImageBatch`)

Placeholder tokens patched by `lipsync_pipeline.py`:
- `__PORTRAIT_IMAGE__` -> Node `1` (`LoadImage.inputs.image`)
- `__AUDIO_PATH__` -> Node `2` (`LoadAudio.inputs.audio`)
- `__OUTPUT_PREFIX__` -> Node `7` (`VHS_VideoCombine.inputs.filename_prefix`)

### B. `workflows/liveportrait_avatar.json`
Required custom node packs in `ComfyUI/custom_nodes/`:
- `ComfyUI-LivePortraitKJ` (`DownloadAndLoadLivePortraitModels`, `LivePortraitCropper`, `LivePortraitProcess`)
- `ComfyUI-VideoHelperSuite` (`VHS_LoadVideo`, `VHS_VideoCombine`)
- Core ComfyUI nodes (`LoadImage`, `LoadAudio`)

Placeholder tokens patched by `lipsync_pipeline.py`:
- `__PORTRAIT_IMAGE__` -> Node `1` (`LoadImage.inputs.image`)
- `__DRIVING_VIDEO__` -> Node `2` (`VHS_LoadVideo.inputs.video`)
- `__AUDIO_PATH__` -> Node `3` (`LoadAudio.inputs.audio`)
- `__OUTPUT_PREFIX__` -> Node `7` (`VHS_VideoCombine.inputs.filename_prefix`)

---

## 4. Environment Variables

- **Hosted Video (`native-video`):** `VIDEO_API_BASE_URL`, `VIDEO_API_KEY`, `VIDEO_MODEL`, `VIDEO_API_SCHEMA` (consumed by `scripts/render_pipeline.py`).
- **TTS Synthesis (`comfy-*` when `--audio` omitted):** `TTS_API_BASE_URL`, `TTS_API_KEY`, `TTS_MODEL`, `TTS_VOICE` (consumed by `scripts/generate_tts.py`).
- **ComfyUI Server (`comfy-*`):** `COMFYUI_URL` (defaults to `http://127.0.0.1:8188`).
