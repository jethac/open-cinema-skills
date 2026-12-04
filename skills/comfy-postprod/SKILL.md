---
name: comfy-postprod
description: "Drive a local or remote ComfyUI server (COMFYUI_URL) via scripts/comfy_runner.py and scripts/angles_control.py for open-weights post-production: SeedVR2 4K upscaling, SAM2 + ProPainter object removal, IC-Light video relighting, Angles 2.0 3D novel-view camera reprojection, PuLID-Flux identity face swap, micro-pore skin/detail restoration, and local LTX/Wan video generation on 16 GB VRAM or 128 GB unified-memory workstations."
---

# ComfyUI Post-Production, Angles 2.0 & Local Generation

Extend your film pipeline beyond hosted generation APIs using a local or LAN ComfyUI server (`COMFYUI_URL`, default `http://127.0.0.1:8188`) driven by the stdlib-only `scripts/comfy_runner.py` and `scripts/angles_control.py` CLIs.

Read [workflows-guide.md](references/workflows-guide.md) for required custom node packs, checkpoint paths, 16 GB VRAM vs. 128 GB unified-memory (DGX Spark / Strix Halo) tuning, LTX/Wan local generation recipes, and full `--set` node-override tables across all 6 bundled workflows.

## 1. Included Post-Production Workflows

| Workflow Template | Pipeline Pass | Core Custom Nodes |
| :--- | :--- | :--- |
| `skills/comfy-postprod/workflows/seedvr2_upscale.json` | 1080p / 4K temporal diffusion upscaling | `VHS_LoadVideo`, `SeedVR2LoadDiTModel`, `SeedVR2LoadVAEModel`, `SeedVR2VideoUpscaler`, `VHS_VideoCombine` |
| `skills/comfy-postprod/workflows/video_inpaint_remove.json` | Object / boom-mic / rig removal | `VHS_LoadVideo`, `DownloadAndLoadSAM2Model`, `Sam2Segmentation`, `ProPainterInpaint`, `VHS_VideoCombine` |
| `skills/comfy-postprod/workflows/video_relight.json` | Directional cinematic video relighting | `VHS_LoadVideo`, `LoadAndApplyICLightUnet`, `LightSource`, `ICLightConditioning`, `KSampler`, `VHS_VideoCombine` |
| `skills/comfy-postprod/workflows/angles_novel_view.json` | Angles 2.0 3D novel-view camera reprojection | `LoadImage`, `UNETLoader`, `StyleModelApply`, `DepthAnythingV2Preprocessor`, `ControlNetApplyAdvanced`, `KSampler`, `SaveImage` |
| `skills/comfy-postprod/workflows/face_swap_pulid.json` | Identity-faithful face swap (wardrobe/lighting locked) | `LoadImage`, `PulidFluxModelLoader`, `PulidFluxInsightFaceLoader`, `ApplyPulidFlux`, `BboxDetectorSEGS`, `ImageCompositeMasked`, `SaveImage` |
| `skills/comfy-postprod/workflows/skin_detail_restore.json` | Micro-pore skin & texture restoration tile-detailer | `LoadImage`, `CheckpointLoaderSimple`, `ControlNetLoader`, `ControlNetApplyAdvanced`, `UltimateSDUpscale`, `SaveImage` |

## 2. Preflight & Dry-Run Before Rendering

Always verify server health, installed nodes, and patched JSON graphs before launching long render jobs:

```bash
# Point at a local or remote workstation (optional; defaults to http://127.0.0.1:8188)
export COMFYUI_URL="http://127.0.0.1:8188"

# 1. Check server GPU/unified memory stats + all post-prod node packs
python scripts/comfy_runner.py --preflight

# 2. Check node availability specifically for one workflow
python scripts/comfy_runner.py \
  --preflight \
  --workflow skills/comfy-postprod/workflows/angles_novel_view.json

# 3. Validate graph links + preview parameter overrides offline (zero network calls)
python scripts/comfy_runner.py \
  --workflow skills/comfy-postprod/workflows/seedvr2_upscale.json \
  --input renders/clips/s01.mp4 \
  --set 4.resolution=1080 \
  --set 4.offload_device=none \
  --dry-run
```

## 3. Running Post-Production Passes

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

### Pass D: Angles 2.0 — 3D Novel-View Camera Control (`scripts/angles_control.py`)
Companion CLI to the Studio UI Angles 2.0 3D gizmo. Deterministically compiles spherical camera coordinates (`--azimuth` `-180..180`, `--elevation` `-45..80`, `--zoom` `0.5..3.0`, `--lens` `18mm..135mm`) or named presets (`front`, `three-quarter-left`, `three-quarter-right`, `profile-left`, `profile-right`, `over-shoulder`, `high-isometric`, `birds-eye`, `low-hero`, `rear`) into a cinematography reprojection prompt and executes via local ComfyUI (`angles_novel_view.json`) or `/v1/images/edits`:

```bash
# 1. Dry-run a high 3/4 isometric preset with ComfyUI graph validation
python scripts/angles_control.py \
  --image assets/plates/hero_plate.png \
  --preset high-isometric \
  --backend comfy \
  --dry-run

# 2. Custom spherical orbit (+45 deg right, -25 deg low hero worm's-eye, 1.3x, 24mm lens) -> ComfyUI
python scripts/angles_control.py \
  --image assets/plates/hero_plate.png \
  --azimuth 45 \
  --elevation -25 \
  --zoom 1.3 \
  --lens 24mm \
  --backend comfy \
  --output renders/angles/hero_low_3q.png

# 3. Cloud / OpenAI-compatible /v1/images/edits backend
python scripts/angles_control.py \
  --image assets/plates/hero_plate.png \
  --preset three-quarter-right \
  --backend api \
  --output renders/angles/hero_3q_right.png

# 4. Emit a ready-to-paste Editing Room V2V layer command (`--op change_angle`)
python scripts/angles_control.py \
  --image assets/plates/hero_plate.png \
  --preset low-hero \
  --emit-editing-room-layer \
  --session edit_session/edit_session.json \
  --shot shot_001
```

### Pass E: Identity-Faithful Face Swap (PuLID-Flux)
Transfer a reference character's facial identity onto a target plate while locking target wardrobe, body pose, and scene lighting via automated YOLO face detection and feathered latent masking (`face_swap_pulid.json`):

```bash
# Upload face reference first (or pass its ComfyUI input filename to node 2.image),
# then supply the target plate via --input (auto-injected into node 1.image):
python scripts/comfy_runner.py \
  --workflow skills/comfy-postprod/workflows/face_swap_pulid.json \
  --input assets/plates/target_scene.png \
  --output renders/recast/target_swapped.png \
  --set 2.image=identity_face_ref.png \
  --set 9.weight=0.90 \
  --set 19.denoise=0.65
```

### Pass F: Micro-Pore Skin & Texture Restoration (Tile Detailer)
Eliminate waxy/plastic AI skin smoothing after face swaps, relighting, or upscaling without drifting facial identity (`skin_detail_restore.json` uses Tile ControlNet `strength=0.85` + `UltimateSDUpscale` at `denoise=0.28`):

```bash
python scripts/comfy_runner.py \
  --workflow skills/comfy-postprod/workflows/skin_detail_restore.json \
  --input renders/recast/target_swapped.png \
  --output renders/recast/target_restored.png \
  --set 8.denoise=0.28 \
  --set 8.upscale_by=1.0 \
  --set 8.seed=1042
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

- **Always preserve frame rate and audio:** Video workflows link `VHS_LoadVideo` output slot `2` (audio) into `VHS_VideoCombine` so dialogue/foley tracks survive post-processing when present; override `frame_rate` on the combine node (`5` or `12`) if your clip is `23.976`, `25`, or `30` fps.
- **Check `16 GB` vs `128 GB` limits before 4K or Flux:** On 16 GB VRAM cards, run `SeedVR2` in `1080` first (`offload_device=cpu`, `batch_size=5`) and keep `flux1-dev` in `fp8_e4m3fn` (`weight_dtype=fp8_e4m3fn`) for `angles_novel_view.json` and `face_swap_pulid.json`. On 128 GB unified-memory systems (DGX Spark / Strix Halo), switch Flux UNet `weight_dtype` to `default` (BF16) and disable SeedVR2 offload (`offload_device=none`).
- **Keep `skin_detail_restore.json` at low denoise (`0.22–0.32`):** Raising `8.denoise` above `0.35` risks altering facial structure; pair `6.strength=0.85` (Tile ControlNet) with `8.denoise=0.28` to restore pores and film grain cleanly.
- **Inspect relit shots for temporal flicker:** Start IC-Light `denoise` at `0.40–0.55`. If fast motion flickers, lower `denoise` or step up to a video-native relighting wrapper (`ComfyUI_Light_A_Video` with Wan2.1) as noted in `workflows-guide.md`.
