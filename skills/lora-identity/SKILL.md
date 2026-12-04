---
name: lora-identity
description: "Open-weights local identity LoRA pipeline (dataset curation, ffprobe/ffmpeg normalization, trigger-token captioning, and ai-toolkit YAML configs for 16 GB consumer GPUs and 128 GB unified-memory DGX Spark / Strix Halo workstations) as an open alternative to hosted character-identity lock-in."
---

# LoRA Identity (Open-Weights Character & Cast Training)

Train portable, open-weights identity LoRAs (`.safetensors`) on your own hardware instead of locking characters inside a hosted vendor service. Once trained, a single identity LoRA works across local still generators (**Flux**, **Qwen-Image**) and local video generators (**Wan 2.1 / 2.2** via `ai-toolkit`, ComfyUI, or `diffusers`), giving you deterministic casting across an entire film or trailer.

Read [dataset-and-training.md](references/dataset-and-training.md) for the complete dataset curation checklist, anti-clone captioning rules, model-specific training notes (Flux, Wan, Qwen), and hyperparameter tables.

## 1. End-to-End Local Identity Workflow

1. **Curate 15–25 Diverse Reference Photos:**
   - Avoid "studio clone" datasets (15 shots from the same photo shoot in one shirt under one softbox). A LoRA trained on uniform studio portraits bakes the studio background, lighting, and collar into the character token.
   - Mix **angles** (front, 3/4 left/right, profile, slight high/low), **lighting** (overcast daylight, warm indoor tungsten, cool shade, rim light), **expressions** (neutral, subtle smile, mid-speech, focused/tense), and **framing** (tight headshot, head-and-shoulders, 3/4 medium, full body).
   - Minimum recommended resolution: `>= 768px` on the short edge (`>= 1024px` ideal). Keep only one clear subject per frame; exclude sunglasses, heavy filters, group photos, and hats obscuring the brow/eyes.
2. **Validate, Normalize, Caption & Generate Config:**
   - Run `skills/lora-identity/scripts/prepare_lora_dataset.py` (stdlib-only Python 3.11 + `ffprobe`/`ffmpeg`).
   - It inspects every candidate image via `ffprobe`, rejects corrupted/tiny/extreme-aspect files, strips bloated EXIF/ICC/XMP metadata into clean baseline JPEGs or PNGs via `ffmpeg`, writes matching `.txt` caption templates, and emits a ready-to-run `ai-toolkit` YAML training config tailored to your GPU profile.
3. **Refine Captions Before Training:**
   - Edit the generated `<image>.txt` files to describe *everything that changes* (pose, wardrobe, lighting, lens framing, environment, expression) while omitting *invariant facial identity traits* (eye color, jawline, nose shape, scars you always want). That forces the trigger token + class word (`<trigger> <class_word>`) to absorb the face and silhouette without overfitting a single shirt or room.
4. **Train with `ai-toolkit`:**
   - Launch `python run.py /path/to/train_config.yaml` inside your local `ai-toolkit` environment.
   - Evaluate intermediate checkpoints (every 250 steps) against 3 unseen prompts (tight close-up, wide action shot, dramatic side-lit portrait) before picking your final `.safetensors`.

## 2. Hardware Profiles

Choose the profile matching your local workstation when running `prepare_lora_dataset.py --profile ...`:

| Profile Flag | Target Hardware | Precision & Quantization | Offload & Batch | Key Training Strategy |
| :--- | :--- | :--- | :--- | :--- |
| `16gb-vram` | Consumer RTX 4060 Ti 16 GB / 4080 / 5080 | `bf16` + `quantize: true` (FP8/NF4 base) | `low_vram: true`, `batch_size: 1`, `grad_accum: 4` | `adamw8bit`, gradient checkpointing ON, `768`/`1024` buckets, LoRA rank `16` |
| `dgx-spark-128gb` | NVIDIA DGX Spark (Grace-Blackwell GB10, 128 GB unified) | Native `bf16`, `quantize: false` | `low_vram: false`, zero CPU offload, `batch_size: 4`, `grad_accum: 1` | Native `adamw`, full 1024–1280 bucketing, LoRA rank `32`, fast unquantized steps |
| `strix-halo-128gb` | AMD Strix Halo (Ryzen AI Max+ 395, 128 GB unified / ROCm) | Native `bf16` (`fp16` fallback), `quantize: false` | `low_vram: false`, zero CPU offload, `batch_size: 2`, `grad_accum: 2` | Native PyTorch `adamw` (avoids CUDA-only `bitsandbytes`), `1024` buckets, LoRA rank `32` |

> **Why 128 GB unified memory changes LoRA training:** On discrete 16 GB cards, quantized base weights + CPU text-encoder offloading + `batch_size: 1` bottleneck step time and slightly soften fine skin/fabric detail. On 128 GB unified workstations (`dgx-spark-128gb` and `strix-halo-128gb`), the entire Flux, Qwen-Image, or Wan 14B model plus optimizer states and multi-image batches stay resident in unified memory in pure `bf16` without PCIe shuttling.

## 3. Running `prepare_lora_dataset.py`

```bash
# 1. Dry-run: validate candidate photos via ffprobe and preview planned captions + YAML config
python skills/lora-identity/scripts/prepare_lora_dataset.py \
  --input-dir assets/cast/elena_raw \
  --output-dir datasets/elena_lora \
  --trigger k7m_elena \
  --class-word person \
  --profile dgx-spark-128gb \
  --model flux \
  --dry-run

# 2. Materialize clean baseline JPEGs, .txt captions, and ai-toolkit YAML config
python skills/lora-identity/scripts/prepare_lora_dataset.py \
  --input-dir assets/cast/elena_raw \
  --output-dir datasets/elena_lora \
  --trigger k7m_elena \
  --class-word person \
  --profile 16gb-vram \
  --model flux

# 3. Strix Halo 128 GB ROCm config for Wan 2.1 character LoRA (PNG output)
python skills/lora-identity/scripts/prepare_lora_dataset.py \
  --input-dir assets/cast/elena_raw \
  --output-dir datasets/elena_wan \
  --trigger k7m_elena \
  --class-word character \
  --profile strix-halo-128gb \
  --model wan \
  --format png
```

## 4. Handoff into Production & ComfyUI

- **Still keyframe generation:** Load the trained `.safetensors` in ComfyUI (`LoraLoader`) or your local Flux/Qwen pipeline to render continuity-locked keyframes for `skills/keyframe-stills` and `skills/character-continuity`.
- **Direct video LoRA:** Train with `--model wan` on `dgx-spark-128gb` or `strix-halo-128gb` (or `16gb-vram` with heavy offload) and apply the resulting LoRA directly inside Wan 2.1 / 2.2 video generation passes via `skills/comfy-postprod` and `scripts/comfy_runner.py`.
- **Anti-overfitting rule:** Start inference LoRA weight at `0.75–0.85` rather than `1.0` when combining identity with strong wardrobe or dramatic cinematic lighting prompts.
