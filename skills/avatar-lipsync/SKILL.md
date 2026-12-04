---
name: avatar-lipsync
description: "Turn a single portrait or character plate plus spoken script or audio into an expressive talking presenter video via scripts/lipsync_pipeline.py across 6 format presets (vlog, podcast, reporter, car-talk, product-demo, game-npc), 7 emotion profiles, and 3 backends (native-video, comfy-latentsync, comfy-liveportrait)."
---

# Avatar & Lipsync Studio

Transform any still character plate or portrait (`--portrait`) plus a written script (`--script` / `--script-file`) or pre-recorded speech track (`--audio`) into a synchronized, camera-aware talking presenter performance via `scripts/lipsync_pipeline.py`.

Read [formats-and-backends.md](references/formats-and-backends.md) for the complete 6-preset cinematography matrix, 7-emotion FACS/WPM table, ComfyUI custom-node requirements, and `--dry-run` / live execution recipes.

---

## 1. Format Presets (`--format`)

| Preset | Default Aspect | Framing & Camera Behavior | Typical Use Case |
| :--- | :--- | :--- | :--- |
| `vlog` | `9:16` | Tight chest-up selfie framing; small-amplitude slow handheld sway | Short-form vertical creator monologues |
| `podcast` | `16:9` | Medium close-up at studio desk with mic edge; locked tripod lens | Long-form commentary, interviews, explainers |
| `reporter` | `16:9` | Waist-up off-center broadcast framing; deep focus ENG lock | News stand-ups, devlogs, field updates |
| `car-talk` | `9:16` | Dashboard-mounted cabin close-up; subtle vehicle vibration | Candid mobile storytelling, commentary |
| `product-demo` | `16:9` | High-key chest-up studio framing with callout space; slow push-in | Software/hardware launches, UGC demos |
| `game-npc` | `16:9` | Hero dialogue close-up with atmospheric key/rim light | RPG dialogue trees, character cutscenes |

---

## 2. Emotion & Delivery Tags (`--emotion`)

All speech durations are estimated from a `~150 WPM` baseline (`2.5 words/sec` + `1.5s` breathing/reaction pad) scaled by the active emotion profile:

| Emotion | Pacing Multiplier | TTS Speed | Vocal & Facial Mechanics |
| :--- | :--- | :--- | :--- |
| `neutral` | `1.00x` | `1.00` | Even conversational cadence, natural blink rhythm, composed jaw |
| `excited` | `1.12x` | `1.08` | Bright projection, lifted outer brows, cheek raise, crisp smile onset |
| `warm` | `0.95x` | `0.96` | Empathetic tone, softened lower eyelids, slight head tilt toward lens |
| `serious` | `0.90x` | `0.94` | Low-register authority, steady unblinking gaze, slight brow knit |
| `skeptical` | `0.92x` | `0.95` | Dry questioning inflection, one-sided brow raise, subtle chin pullback |
| `urgent` | `1.15x` | `1.10` | Pressurized forward momentum, sharp nasal inhale, furrowed inner brows |
| `whisper` | `0.82x` | `0.88` | Hushed close-mic undertone, parted lips, minimal head displacement |

---

## 3. Three Execution Backends (`--backend`)

### A. `native-video` (Hosted `/v1/videos` Manifest Generator)
Compiles an `i2va`-ready `manifest.json` using `<Picture 1>` 0.00s anchoring, `<d>[Language] ...</d>` spoken dialogue tags, and automatic `4s–15s` shot chunking compatible with `scripts/validate_manifest.py` and `scripts/render_pipeline.py`:

```bash
# Dry-run plan + WPM duration estimate + manifest JSON
python scripts/lipsync_pipeline.py \
  --portrait assets/characters/host_plate.png \
  --script "Welcome back to the studio. Today we are testing real-time motion transfer." \
  --format podcast \
  --emotion warm \
  --backend native-video \
  --dry-run

# Write manifest and render immediately via render_pipeline.py
python scripts/lipsync_pipeline.py \
  --portrait assets/characters/host_plate.png \
  --script "Breaking update from the launch pad—ignition sequence starts in ten seconds." \
  --format reporter \
  --emotion urgent \
  --backend native-video \
  --out-manifest renders/reporter.manifest.json \
  --execute
```

### B. `comfy-latentsync` (Audio-Driven Lip Sync on ComfyUI)
Optionally synthesizes speech from `--script` via `scripts/generate_tts.py` (`/v1/audio/speech`), patches `skills/avatar-lipsync/workflows/latentsync_lipsync.json` (`__PORTRAIT_IMAGE__`, `__AUDIO_PATH__`, `__OUTPUT_PREFIX__`), and runs on `COMFYUI_URL`:

```bash
python scripts/lipsync_pipeline.py \
  --portrait assets/characters/npc_portrait.png \
  --audio audio/npc_line01.wav \
  --format game-npc \
  --emotion serious \
  --backend comfy-latentsync \
  --output renders/npc_line01.mp4
```

### C. `comfy-liveportrait` (Driving Video + Portrait Expression Transfer)
Transfers head tilt, blink cadence, and facial micro-expressions from a `--driving-video` onto `--portrait` via `skills/avatar-lipsync/workflows/liveportrait_avatar.json` while muxing `--audio` (or synthesized TTS):

```bash
python scripts/lipsync_pipeline.py \
  --portrait assets/characters/presenter.png \
  --driving-video assets/motion/host_head_nods.mp4 \
  --script "Here is a quick look at the new interface before we ship." \
  --format product-demo \
  --emotion excited \
  --backend comfy-liveportrait \
  --output renders/demo_intro.mp4
```

---

## 4. Production Guardrails

- **Always dry-run first:** Pass `--dry-run` to inspect WPM runtime estimates, auto-chunked shot durations, and patched ComfyUI node inputs with zero GPU or API cost.
- **Keep dialogue inside `15s` per shot in `native-video`:** `lipsync_pipeline.py` automatically splits scripts longer than `~32` words into chained `i2va` shots (`chain_from`), keeping every shot within `floor(2.5 * (D - 1.5))` words.
- **Match portrait framing to the chosen preset:** For `vlog` or `car-talk` (`9:16`), supply a vertical or generously framed portrait so center cropping does not clip chin or forehead landmarks.
- **Check ComfyUI node packs before live dispatch:** Verify `LatentSyncNode` / `LivePortraitProcess` via `python scripts/comfy_runner.py --preflight --workflow skills/avatar-lipsync/workflows/latentsync_lipsync.json`.
