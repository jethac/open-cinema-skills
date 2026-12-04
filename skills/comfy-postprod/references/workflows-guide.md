# ComfyUI Post-Production, Angles 2.0 & Local Generation Reference

Detailed setup, required custom nodes, checkpoints, hardware memory tuning (16 GB discrete vs. 128 GB unified memory), `scripts/angles_control.py` recipes, and `--set` parameter tables for all 6 bundled workflows.

---

## 1. Required Custom Nodes & Checkpoints

Install these extensions inside `ComfyUI/custom_nodes/` (via ComfyUI-Manager or `git clone` + `pip install -r requirements.txt` inside your ComfyUI environment):

| Workflow | Custom Node Repository | Key Node `class_type`s | Recommended Model Checkpoints |
| :--- | :--- | :--- | :--- |
| **Video Workflows** | `ComfyUI-VideoHelperSuite` | `VHS_LoadVideo`, `VHS_VideoCombine` | Uses system `ffmpeg` |
| **SeedVR2 Upscale** | `ComfyUI-SeedVR2_VideoUpscaler` | `SeedVR2LoadDiTModel`, `SeedVR2LoadVAEModel`, `SeedVR2VideoUpscaler` | `seedvr2_ema_7b_fp16.safetensors` (or `seedvr2_ema_3b_fp16.safetensors` for 16 GB) + `ema_vae_fp16.safetensors` |
| **Video Inpaint / Remove** | `ComfyUI-segment-anything-2` + `ComfyUI_ProPainter_Nodes` | `DownloadAndLoadSAM2Model`, `Sam2Segmentation`, `ProPainterInpaint` | `sam2.1_hiera_base_plus.safetensors` (auto-downloaded by SAM2 loader) + ProPainter weights (`ProPainter.pth`, `raft-things.pth`, `recurrent_flow_completion.pth`) |
| **Video Relight** | `ComfyUI-IC-Light` | `LoadAndApplyICLightUnet`, `LightSource`, `ICLightConditioning` | Base SD1.5 photoreal checkpoint (`epicrealism_naturalSinRC1VAE.safetensors`) + `iclight_sd15_fc.safetensors` |
| **Angles 2.0 Novel View** | Core ComfyUI + `comfyui_controlnet_aux` | `UNETLoader`, `StyleModelApply`, `DepthAnythingV2Preprocessor`, `ControlNetApplyAdvanced`, `FluxGuidance` | `flux1-dev.safetensors` + `clip_l.safetensors` + `t5xxl_fp8_e4m3fn.safetensors` + `ae.safetensors` + `flux1-redux-dev.safetensors` + `sigclip_vision_patch14_384.safetensors` + `depth_anything_v2_vitl.pth` + `flux-depth-controlnet-v3.safetensors` |
| **PuLID Face Swap** | `ComfyUI_PuLID_Flux_ll` + `ComfyUI-Impact-Pack` | `PulidFluxModelLoader`, `PulidFluxInsightFaceLoader`, `PulidFluxEvaClipLoader`, `ApplyPulidFlux`, `UltralyticsDetectorProvider`, `BboxDetectorSEGS`, `SegsToCombinedMask`, `FeatherMask` | `flux1-dev.safetensors` + `pulid_flux_v0.9.1.safetensors` + InsightFace `antelopev2` + `bbox/face_yolov8m.pt` |
| **Skin / Detail Restore** | `ComfyUI_UltimateSDUpscale` | `CheckpointLoaderSimple`, `ControlNetLoader`, `ControlNetApplyAdvanced`, `UpscaleModelLoader`, `UltimateSDUpscale` | `epicrealism_naturalSinRC1VAE.safetensors` + `control_v11f1e_sd15_tile.pth` + `1x-ITF-SkinDiffDetail-Lite-v1.pth` (or `4x-UltraSharp.pth` with `upscale_by=1.0`) |
| **Local LTX / Wan Gen** | `ComfyUI-WanVideoWrapper` or core ComfyUI `WanImageToVideo` / `ComfyUI-LTXVideo` | `WanVideoSampler`, `LTXVConditioning`, `LoraLoader` | `wan2.1_i2v_720p_14B_bf16.safetensors`, `wan2.1_t2v_14B_bf16.safetensors`, or `ltx-video-2b-v0.9.5.safetensors` |

---

## 2. Hardware Memory Tuning (16 GB VRAM vs. 128 GB Unified)

| Pass | `16gb-vram` (Consumer RTX) | `dgx-spark-128gb` (DGX Spark Unified) | `strix-halo-128gb` (AMD ROCm Unified) |
| :--- | :--- | :--- | :--- |
| **SeedVR2 4K Upscale** | Use `seedvr2_ema_3b_fp16.safetensors` or `7b` with `offload_device="cpu"`, `batch_size=5`, `temporal_overlap=2`, `resolution=1080` (or `2160` short clips) | Use `seedvr2_ema_7b_fp16.safetensors`, `offload_device="none"`, `batch_size=9–13`, `temporal_overlap=3`, native `resolution=2160` | Use `seedvr2_ema_7b_fp16.safetensors`, `offload_device="none"`, `batch_size=7–9`, `temporal_overlap=2`, `resolution=2160` |
| **SAM2 + ProPainter** | `precision="fp16"`, cap frame load (`frame_load_cap=120`) at `1280x720` if VRAM spikes | `precision="bf16"`, full clip length at `1920x1080` (`width=1920`, `height=1080`) | `precision="bf16"`, full clip length at `1920x1080`; ensure ROCm PyTorch supports Flash/SDPA |
| **IC-Light Relight** | Runs comfortably in <8 GB VRAM at `1280x720`; batch long clips via `frame_load_cap` + `skip_first_frames` | Can upgrade to `ComfyUI_Light_A_Video` (Wan2.1 backbone) in `bf16` for zero-flicker temporal relighting | Native `bf16` IC-Light or `Light_A_Video` with `PYTORCH_HIP_ALLOC_CONF=expandable_segments:True` |
| **Angles 2.0 Novel View** | Keep `2.weight_dtype="fp8_e4m3fn"` and `3.clip_name2="t5xxl_fp8_e4m3fn.safetensors"`; keep DepthAnything `12.resolution=768` if tight on VRAM | Set `2.weight_dtype="default"` (BF16) and `3.clip_name2="t5xxl_fp16.safetensors"` for maximum spatial fidelity; keep all models resident (`--highvram`) | Set `2.weight_dtype="default"` (BF16) with unified memory (`--highvram`); use `12.resolution=1024` |
| **PuLID-Flux Face Swap** | Keep `3.weight_dtype="fp8_e4m3fn"` and `7.provider="CUDA"`; fits inside 16 GB with sequential model offload | Set `3.weight_dtype="default"` (BF16) + `7.provider="CUDA"` with zero CPU swap | Set `3.weight_dtype="default"` (BF16) and `7.provider="ROCM"` (or `"CPU"` if ONNX ROCm EP is unavailable) |
| **Skin Detail Restore** | Runs in <6 GB VRAM (`tile_width=512`, `tile_height=512`, `upscale_by=1.0`) | Can raise `tile_width=768`, `tile_height=768` or `upscale_by=2.0` for 4K still finishing | Runs natively in BF16/FP16; `tile_width=512–768`, `upscale_by=1.0` or `2.0` |
| **Local Wan 14B / LTX** | Use FP8 quantized Wan 14B (`fp8_e4m3fn`) or LTX-2B (`bf16`) with aggressive block offload | Run unquantized `wan2.1_14B_bf16` + identity LoRA at `720p` with zero block swapping | Run unquantized `wan2.1_14B_bf16` + identity LoRA with unified memory (`--highvram`) |

---

## 3. Node Override Tables (`--set node.field=value`)

`scripts/comfy_runner.py` supports overrides by numeric node ID (`4.resolution=1080`) or `_meta.title` (`"SeedVR2 Video Upscaler.resolution=1080"`), automatically parsing integers, floats, booleans (`true`/`false`), and JSON arrays/objects.

### A. `workflows/seedvr2_upscale.json`

| Node ID | `_meta.title` | Key Overridable Fields | Default | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `1` | `Load Input Video` | `video`, `force_rate`, `frame_load_cap`, `skip_first_frames` | `"input.mp4"`, `0`, `0`, `0` | `--input` sets `1.video` automatically after upload |
| `2` | `Load SeedVR2 DiT` | `model_name`, `offload_device` | `"seedvr2_ema_7b_fp16.safetensors"`, `"cpu"` | Set `offload_device=none` on 128 GB unified systems |
| `3` | `Load SeedVR2 VAE` | `model_name`, `offload_device` | `"ema_vae_fp16.safetensors"`, `"cpu"` | Set `offload_device=none` on 128 GB unified systems |
| `4` | `SeedVR2 Video Upscaler` | `resolution`, `batch_size`, `temporal_overlap`, `color_correction`, `seed`, `offload_device` | `2160`, `5`, `2`, `"lab"`, `42`, `"cpu"` | `resolution` targets short edge (`1080` = FHD, `2160` = 4K UHD); keep `batch_size >= 5` and odd (`5`, `9`, `13`) |
| `5` | `Save Upscaled Video` | `frame_rate`, `filename_prefix`, `crf`, `format` | `24.0`, `"seedvr2_4k"`, `17`, `"video/h264-mp4"` | Lower `crf` (`15–17`) preserves fine grain |

### B. `workflows/video_inpaint_remove.json`

| Node ID | `_meta.title` | Key Overridable Fields | Default | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `1` | `Load Input Video` | `video`, `frame_load_cap`, `skip_first_frames` | `"input.mp4"`, `0`, `0` | `--input` sets `1.video` automatically |
| `2` | `Load SAM2 Model` | `model`, `device`, `precision` | `"sam2.1_hiera_base_plus.safetensors"`, `"cuda"`, `"bf16"` | Use `"fp16"` on older GPUs without native BF16 |
| `3` | `SAM2 Target Mask` | `coordinates_positive`, `coordinates_negative`, `individual_objects` | `"[{\"x\": 640, \"y\": 360}]"`, `"[]"`, `false` | Pass JSON pixel coordinates on frame 0 pointing at the object to remove; add negative points to protect foreground actors |
| `4` | `ProPainter Video Inpaint` | `width`, `height`, `mask_dilates`, `flow_mask_dilates` | `1280`, `720`, `5`, `8` | Match `width`/`height` to source clip (or divisible-by-8 dimensions); increase `mask_dilates` (`6–10`) if halo edges remain |
| `5` | `Save Cleaned Video` | `frame_rate`, `filename_prefix`, `crf` | `24.0`, `"inpaint_clean"`, `18` | Set `frame_rate` to match source clip |

### C. `workflows/video_relight.json`

| Node ID | `_meta.title` | Key Overridable Fields | Default | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `1` | `Load Input Video` | `video`, `frame_load_cap`, `skip_first_frames` | `"input.mp4"`, `0`, `0` | `--input` sets `1.video` automatically |
| `2` | `Load Relight Base Model` | `ckpt_name` | `"epicrealism_naturalSinRC1VAE.safetensors"` | Must be an SD 1.5 checkpoint compatible with `iclight_sd15_fc.safetensors` |
| `3` | `Load IC-Light UNet` | `model_path` | `"iclight_sd15_fc.safetensors"` | Foreground-conditioned IC-Light UNet |
| `4` | `Positive Relight Prompt` | `text` | `"warm golden hour rim lighting..."` | Describe target light temperature, direction, and atmosphere |
| `5` | `Negative Relight Prompt` | `text` | `"harsh flat flash..."` | Suppress flicker and overexposure |
| `6` | `Directional Light Map` | `light_position`, `multiplier`, `start_color`, `end_color`, `width`, `height` | `"Left Light"`, `1.0`, `"255, 220, 175"`, `"20, 28, 48"`, `1280`, `720` | Common `light_position` presets: `"Left Light"`, `"Right Light"`, `"Top Light"`, `"Bottom Light"`, `"Circle Light"`; match `width`/`height` to clip |
| `10` | `Relight Sampler` | `seed`, `steps`, `cfg`, `denoise`, `sampler_name`, `scheduler` | `42`, `20`, `2.5`, `0.55`, `"dpmpp_2m"`, `"karras"` | Keep `denoise` between `0.35` and `0.60` to preserve original facial detail and reduce inter-frame drift |
| `12` | `Save Relit Video` | `frame_rate`, `filename_prefix`, `crf` | `24.0`, `"relit_video"`, `18` | Set `frame_rate` to match source clip |

### D. `workflows/angles_novel_view.json`

| Node ID | `_meta.title` | Key Overridable Fields | Default | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `1` | `Load Input Plate` | `image` | `"__INPUT_IMAGE__"` | Patched automatically by `angles_control.py` or `comfy_runner.py --input` |
| `2` | `Load Flux UNet` | `unet_name`, `weight_dtype` | `"flux1-dev.safetensors"`, `"fp8_e4m3fn"` | Set `weight_dtype=default` on 128 GB unified-memory workstations |
| `5` | `Positive Angle Prompt` | `text` | `"__ANGLE_PROMPT__"` | Compiled deterministically by `scripts/angles_control.py` |
| `6` | `Negative Angle Prompt` | `text` | `"__NEGATIVE_PROMPT__"` | Suppresses anatomy warp and flat sticker look |
| `10` | `Apply Redux Identity Conditioning` | `strength`, `strength_type` | `0.85`, `"multiply"` | Lower to `0.65–0.75` for extreme rear/overhead rotations (`>90°` azimuth or `>55°` elevation) |
| `11` | `Flux Angle Guidance` | `guidance` | `3.5` | Standard Flux guidance scale |
| `12` | `Estimate Structural Depth` | `resolution` | `1024` | DepthAnythingV2 resolution; lower to `768` if VRAM-bound |
| `14` | `Apply Depth Structure ControlNet` | `strength`, `end_percent` | `0.45`, `0.65` | Lower `strength` (`0.25–0.35`) when changing camera orbit steeply so geometry can rotate freely |
| `16` | `Novel-View Reprojection Sampler` | `seed`, `steps`, `cfg`, `denoise` | `42`, `24`, `1.0`, `0.72` | Raise `denoise` (`0.78–0.85`) for wide `90°–180°` reprojections; lower (`0.55–0.65`) for subtle `15°–30°` shifts |
| `18` | `Save Novel-View Image` | `filename_prefix` | `"__OUTPUT_PREFIX__"` | Patched from `--output` stem by `angles_control.py` |

### E. `workflows/face_swap_pulid.json`

| Node ID | `_meta.title` | Key Overridable Fields | Default | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `1` | `Load Target Scene Image` | `image` | `"__TARGET_IMAGE__"` | Base scene plate whose wardrobe, pose, and lighting are preserved; `--input` sets this automatically |
| `2` | `Load Identity Face Reference` | `image` | `"__FACE_IMAGE__"` | Clean portrait/turnaround reference of the target actor; override via `--set 2.image=<uploaded_face.png>` |
| `3` | `Load Flux UNet` | `unet_name`, `weight_dtype` | `"flux1-dev.safetensors"`, `"fp8_e4m3fn"` | Use `default` (BF16) on 128 GB unified systems |
| `7` | `Load PuLID InsightFace` | `provider` | `"CUDA"` | Set `"ROCM"` or `"CPU"` on non-NVIDIA systems |
| `9` | `Apply PuLID-Flux Identity` | `weight`, `start_at`, `end_at` | `0.9`, `0.0`, `1.0` | Identity strength (`0.80–1.00`); reduce slightly (`0.75`) if expression transfer looks stiff |
| `15` | `Detect Target Face Region` | `threshold`, `dilation`, `crop_factor` | `0.5`, `16`, `1.5` | YOLO face bounding-box mask settings; raise `dilation` (`24–32`) for broader hairline/jaw blending |
| `17` | `Feather Face Blend Mask` | `left`, `top`, `right`, `bottom` | `24`, `24`, `24`, `24` | Feathers mask edges before `ImageCompositeMasked` blends the swapped face onto node `1` |
| `19` | `PuLID Face Swap Sampler` | `seed`, `steps`, `cfg`, `denoise` | `42`, `20`, `1.0`, `0.65` | Keep `denoise` around `0.55–0.75` to blend lighting direction cleanly with target plate |
| `22` | `Save Face-Swapped Image` | `filename_prefix` | `"__OUTPUT_PREFIX__"` | Output image prefix |

### F. `workflows/skin_detail_restore.json`

| Node ID | `_meta.title` | Key Overridable Fields | Default | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `1` | `Load Plate Image` | `image` | `"__INPUT_IMAGE__"` | `--input` sets this automatically after upload |
| `2` | `Load Photoreal Detail Checkpoint` | `ckpt_name` | `"epicrealism_naturalSinRC1VAE.safetensors"` | SD 1.5 photorealistic checkpoint for skin micro-texture |
| `3` | `Positive Skin Texture Prompt` | `text` | `"natural human skin micro-pores..."` | Steers tile restoration toward pores, vellus hair, and film grain |
| `6` | `Apply Tile ControlNet` | `strength`, `end_percent` | `0.85`, `1.0` | High Tile ControlNet strength locks facial identity and color fidelity |
| `7` | `Load Texture Upscale Model` | `model_name` | `"1x-ITF-SkinDiffDetail-Lite-v1.pth"` | Can swap to `"4x-UltraSharp.pth"` with `8.upscale_by=1.0` (or `2.0` to upscale simultaneously) |
| `8` | `Tile Skin Detailer` | `upscale_by`, `seed`, `steps`, `cfg`, `denoise`, `tile_width`, `tile_height` | `1.0`, `42`, `20`, `5.5`, `0.28`, `512`, `512` | Keep `denoise` between `0.22` and `0.32` (`0.28` default) to eliminate waxy skin without facial drift |
| `9` | `Save Restored Image` | `filename_prefix` | `"__OUTPUT_PREFIX__"` | Output image prefix |

---

## 4. `angles_control.py` Preset Matrix & API Reference

`scripts/angles_control.py` compiles `(azimuth, elevation, zoom, lens)` into deterministic cinematography prompts and unit spherical `camera_vector` coordinates matching the Studio UI Angles 2.0 3D gizmo:

| Preset (`--preset`) | Azimuth (`-180..180`) | Elevation (`-45..80`) | Zoom (`0.5..3.0`) | Lens | Typical Use |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `front` | `0°` | `0°` | `1.0x` | `50mm` | Neutral eye-level master plate |
| `three-quarter-left` | `-45°` | `+10°` | `1.2x` | `50mm` | Classic cinematic 3/4 character coverage (camera left) |
| `three-quarter-right` | `+45°` | `+10°` | `1.2x` | `50mm` | Classic cinematic 3/4 character coverage (camera right) |
| `profile-left` | `-90°` | `0°` | `1.2x` | `85mm` | Left lateral silhouette / dialogue profile |
| `profile-right` | `+90°` | `0°` | `1.2x` | `85mm` | Right lateral silhouette / dialogue profile |
| `over-shoulder` | `-135°` | `+8°` | `1.4x` | `50mm` | Conversational OTS reverse angle |
| `high-isometric` | `+45°` | `+40°` | `0.9x` | `35mm` | Elevated 3/4 tactical/gameplay isometric camera |
| `birds-eye` | `0°` | `+75°` | `0.8x` | `24mm` | Steep overhead top-down architectural view |
| `low-hero` | `+25°` | `-30°` | `1.1x` | `24mm` | Dramatic low worm's-eye hero framing |
| `rear` | `180°` | `+5°` | `1.0x` | `35mm` | Reverse follow shot from behind subject |

Any preset can be overridden per axis (for example `--preset high-isometric --azimuth -60 --zoom 1.15 --lens 24mm`).

### Backends & Integration
- **`--backend comfy`:** Patches `skills/comfy-postprod/workflows/angles_novel_view.json`, validates the graph via `comfy_runner.validate_workflow_graph`, and executes through `scripts/comfy_runner.py`.
- **`--backend api`:** Posts `multipart/form-data` (`image`, `model`, `prompt`, `n=1`, `response_format=b64_json`) to `$IMAGE_API_BASE_URL/images/edits` (using `IMAGE_EDIT_MODEL` or `IMAGE_MODEL` and `IMAGE_API_KEY`).
- **`--emit-editing-room-layer`:** Outputs a ready-to-paste `python scripts/editing_room.py add-layer <session> --shot <shot_id> --op change_angle --prompt "..." --ref <plate> --backend api` command for non-destructive shot-level V2V reshoots.

---

## 5. `comfy_runner.py` API Protocol Summary

1. **Preflight (`--preflight`):** Calls `GET /system_stats` for device/VRAM inventory and `GET /object_info` to check registered node classes. Exit code is `1` if `--workflow` (or `--nodes`) specifies any node missing from `/object_info`.
2. **Dry-run (`--dry-run`):** Parses the JSON workflow, applies `--set` overrides, validates every node (`class_type`, `inputs`), verifies every link `["node_id", slot]` targets an existing node with no cycles, and prints the resulting API JSON to `stdout` without touching the network.
3. **Live execution:**
   - Uploads `--input` via `POST /upload/image` (`multipart/form-data`, `type=input`, `overwrite=true`) and injects the returned filename into `VHS_LoadVideo` / `LoadVideo` / `LoadImage` (or `--input-node`).
   - Queues `POST /prompt` with `{"prompt": <workflow>, "client_id": <uuid>}`.
   - Polls `GET /history/{prompt_id}` until outputs appear or an error status is reported.
   - Downloads media via `GET /view?filename=...&subfolder=...&type=...` and writes to `--output`.
