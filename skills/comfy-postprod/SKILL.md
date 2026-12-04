---
name: comfy-postprod
description: "Drive a local or remote ComfyUI server (COMFYUI_URL) via scripts/comfy_runner.py for open-weights video post-production (SeedVR2 4K upscaling, SAM2 + ProPainter object removal, IC-Light video relighting) and local LTX/Wan video generation on 16 GB VRAM or 128 GB unified-memory workstations."
---

# ComfyUI Post-Production & Local Video Runner

Extend your film pipeline beyond hosted generation APIs using a local or LAN ComfyUI server (`COMFYUI_URL`, default `http://127.0.0.1:8188`) driven by the stdlib-only `scripts/comfy_runner.py` CLI.

Read [workflows-guide.md](references/workflows-guide.md) for required custom node packs, checkpoint paths, 16 GB VRAM vs. 128 GB unified-memory tuning, LTX/Wan local generation recipes, and full `--set` node-override tables.

## 1. Included Post-Production Workflows

| Workflow Template | Pipeline Pass | Core Custom Nodes |
| :--- | :--- | :--- |
| `skills/comfy-postprod/workflows/seedvr2_upscale.json` | 1080p / 4K temporal diffusion upscaling | `VHS_LoadVideo`, `SeedVR2LoadDiTModel`, `SeedVR2LoadVAEModel`, `SeedVR2VideoUpscaler`, `VHS_VideoCombine` |
| `skills/comfy-postprod/workflows/video_inpaint_remove.json` | Object / boom-mic / rig removal | `VHS_LoadVideo`, `DownloadAndLoadSAM2Model`, `Sam2Segmentation`, `ProPainterInpaint`, `VHS_VideoCombine` |
| `skills/comfy-postprod/workflows/video_relight.json` | Directional cinematic video relighting | `VHS_LoadVideo`, `LoadAndApplyICLightUnet`, `LightSource`, `ICLightConditioning`, `KSampler`, `VHS_VideoCombine` |

## 2. Preflight & Dry-Run Before Rendering

Always verify server health, installed nodes, and patched JSON graphs before launching long video jobs:

```bash
# Point at a local or remote workstation (optional; defaults to http://127.0.0.1:8188)
export COMFYUI_URL="http://127.0.0.1:8188"

# 1. Check server GPU/unified memory stats + all post-prod node packs
python scripts/comfy_runner.py --preflight

# 2. Check node availability specifically for one workflow
python scripts/comfy_runner.py \
  --preflight \
  --workflow skills/comfy-postprod/workflows/seedvr2_upscale.json

# 3. Validate graph links + preview parameter overrides offline (zero network calls)
python scripts/comfy_runner.py \
  --workflow skills/comfy-postprod/workflows/seedvr2_upscale.json \
  --input renders/clips/s01.mp4 \
  --set 4.resolution=1080 \
  --set 4.offload_device=none \
  --dry-run
```

## 3. Running Post-Production Passes (`scripts/comfy_runner.py`)

### Pass A: SeedVR2 4K Video Upscaling
Upscale 480p/768p/1080p generated shots to crisp 4K (`2160`) with temporal overlap and LAB color correction:

```bash
# 128 GB unified-memory workstation (DGX Spark / Strix Halo): keep DiT/VAE resident (no CPU offload)
python scripts/comfy_runner.py \
  --workflow skills/comfy-postprod/workflows/seedvr2_upscale.json \
  --input renders/clips/s01.mp4 \
  --output renders/upscaled/s01_4k.mp4 \
  --set 2.offload_device=none \
  --set 3.offload_device=none \
  --set 4.offload_device=none \
  --set 4.resolution=2160 \
  --set 4.batch_size=9

# 16 GB consumer GPU: retain CPU offload and smaller temporal chunk size
python scripts/comfy_runner.py \
  --workflow skills/comfy-postprod/workflows/seedvr2_upscale.json \
  --input renders/clips/s01.mp4 \
  --output renders/upscaled/s01_1080p.mp4 \
  --set 4.resolution=1080 \
  --set 4.batch_size=5
```

### Pass B: Video Inpainting & Object Removal (SAM2 + ProPainter)
Point SAM2 at pixel coordinates `(x, y)` of an unwanted object (microphone, wire, modern sign) and let ProPainter propagate optical-flow fills cleanly across frames:

```bash
python scripts/comfy_runner.py \
  --workflow skills/comfy-postprod/workflows/video_inpaint_remove.json \
  --input renders/clips/s02.mp4 \
  --output renders/clean/s02_clean.mp4 \
  --set '3.coordinates_positive=[{"x": 920, "y": 140}]' \
  --set 4.width=1280 \
  --set 4.height=720 \
  --set 4.mask_dilates=6
```

### Pass C: Directional Video Relighting (IC-Light)
Match the key-light direction and color temperature of a shot to neighboring cuts in your edit:

```bash
python scripts/comfy_runner.py \
  --workflow skills/comfy-postprod/workflows/video_relight.json \
  --input renders/clips/s03.mp4 \
  --output renders/relit/s03_golden.mp4 \
  --set "4.text=warm amber sunset rim light from camera right, deep teal shadows, cinematic film texture" \
  --set "6.light_position=Right Light" \
  --set "6.start_color=255, 195, 130" \
  --set 10.denoise=0.45
```

## 4. Local Open-Weights LTX & Wan Video Generation

Any ComfyUI workflow exported via **Save (API Format)**—including local **Wan 2.1 / 2.2 (T2V/I2V)** with your `lora-identity` `.safetensors` or fast **LTX-Video / LTX-2** draft passes—runs directly through `scripts/comfy_runner.py`:

```bash
python scripts/comfy_runner.py \
  --preflight \
  --workflow path/to/wan21_i2v_lora_api.json

python scripts/comfy_runner.py \
  --workflow path/to/wan21_i2v_lora_api.json \
  --input assets/plates/hero_plate.jpg \
  --output renders/clips/s04_local.mp4 \
  --set 6.text="k7m_elena person walks slowly across a wet cedar porch at dusk, 35mm anamorphic" \
  --set 10.seed=1042
```

See [workflows-guide.md](references/workflows-guide.md) for recommended Wan/LTX model checkpoints and memory settings across 16 GB and 128 GB systems.

## 5. Production Guardrails

- **Always preserve frame rate and audio:** The bundled workflows link `VHS_LoadVideo` output slot `2` (audio) into `VHS_VideoCombine` so dialogue/foley tracks survive post-processing when present; override `frame_rate` on the combine node (`5` or `12`) if your clip is `23.976`, `25`, or `30` fps.
- **Check `16 GB` vs `128 GB` limits before 4K:** On 16 GB VRAM cards, run `SeedVR2` in `1080` first or enable `offload_device=cpu` and `batch_size=5` (or use the `3b` checkpoint) before attempting `2160`.
- **Inspect relit shots for temporal flicker:** Start IC-Light `denoise` at `0.40–0.55`. If fast motion flickers, lower `denoise` or step up to a video-native relighting wrapper (`ComfyUI_Light_A_Video` with Wan2.1) as noted in `workflows-guide.md`.
