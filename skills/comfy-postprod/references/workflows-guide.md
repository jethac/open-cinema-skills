# ComfyUI Post-Production & Local Generation Reference

Detailed setup, required custom nodes, checkpoints, hardware memory tuning (16 GB discrete vs. 128 GB unified memory), and `--set` parameter tables for `scripts/comfy_runner.py`.

---

## 1. Required Custom Nodes & Checkpoints

Install these extensions inside `ComfyUI/custom_nodes/` (via ComfyUI-Manager or `git clone` + `pip install -r requirements.txt` inside your ComfyUI environment):

| Workflow | Custom Node Repository | Key Node `class_type`s | Recommended Model Checkpoints |
| :--- | :--- | :--- | :--- |
| **All Workflows** | `ComfyUI-VideoHelperSuite` | `VHS_LoadVideo`, `VHS_VideoCombine` | Uses system `ffmpeg` |
| **SeedVR2 Upscale** | `ComfyUI-SeedVR2_VideoUpscaler` | `SeedVR2LoadDiTModel`, `SeedVR2LoadVAEModel`, `SeedVR2VideoUpscaler` | `seedvr2_ema_7b_fp16.safetensors` (or `seedvr2_ema_3b_fp16.safetensors` for 16 GB) + `ema_vae_fp16.safetensors` |
| **Video Inpaint / Remove** | `ComfyUI-segment-anything-2` + `ComfyUI_ProPainter_Nodes` | `DownloadAndLoadSAM2Model`, `Sam2Segmentation`, `ProPainterInpaint` | `sam2.1_hiera_base_plus.safetensors` (auto-downloaded by SAM2 loader) + ProPainter weights (`ProPainter.pth`, `raft-things.pth`, `recurrent_flow_completion.pth`) |
| **Video Relight** | `ComfyUI-IC-Light` | `LoadAndApplyICLightUnet`, `LightSource`, `ICLightConditioning` | Base SD1.5 photoreal checkpoint (`epicrealism_naturalSinRC1VAE.safetensors`) + `iclight_sd15_fc.safetensors` |
| **Local LTX / Wan Gen** | `ComfyUI-WanVideoWrapper` or core ComfyUI `WanImageToVideo` / `ComfyUI-LTXVideo` | `WanVideoSampler`, `LTXVConditioning`, `LoraLoader` | `wan2.1_i2v_720p_14B_bf16.safetensors`, `wan2.1_t2v_14B_bf16.safetensors`, or `ltx-video-2b-v0.9.5.safetensors` |

---

## 2. Hardware Memory Tuning (16 GB VRAM vs. 128 GB Unified)

| Pass | `16gb-vram` (Consumer RTX) | `dgx-spark-128gb` (Grace-Blackwell Unified) | `strix-halo-128gb` (AMD ROCm Unified) |
| :--- | :--- | :--- | :--- |
| **SeedVR2 4K Upscale** | Use `seedvr2_ema_3b_fp16.safetensors` or `7b` with `offload_device="cpu"`, `batch_size=5`, `temporal_overlap=2`, `resolution=1080` (or `2160` short clips) | Use `seedvr2_ema_7b_fp16.safetensors`, `offload_device="none"`, `batch_size=9–13`, `temporal_overlap=3`, native `resolution=2160` | Use `seedvr2_ema_7b_fp16.safetensors`, `offload_device="none"`, `batch_size=7–9`, `temporal_overlap=2`, `resolution=2160` |
| **SAM2 + ProPainter** | `precision="fp16"`, cap frame load (`frame_load_cap=120`) at `1280x720` if VRAM spikes | `precision="bf16"`, full clip length at `1920x1080` (`width=1920`, `height=1080`) | `precision="bf16"`, full clip length at `1920x1080`; ensure ROCm PyTorch supports Flash/SDPA |
| **IC-Light Relight** | Runs comfortably in <8 GB VRAM at `1280x720`; batch long clips via `frame_load_cap` + `skip_first_frames` | Can upgrade to `ComfyUI_Light_A_Video` (Wan2.1 backbone) in `bf16` for zero-flicker temporal relighting | Native `bf16` IC-Light or `Light_A_Video` with `PYTORCH_HIP_ALLOC_CONF=expandable_segments:True` |
| **Local Wan 14B / LTX** | Use FP8 quantized Wan 14B (`fp8_e4m3fn`) or LTX-2B (`bf16`) with aggressive block offload | Run unquantized `wan2.1_14B_bf16` + identity LoRA at `720p` with zero block swapping | Run unquantized `wan2.1_14B_bf16` + identity LoRA with unified memory (`--highvram` / `--novram` disabled) |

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

---

## 4. `comfy_runner.py` API Protocol Summary

1. **Preflight (`--preflight`):** Calls `GET /system_stats` for device/VRAM inventory and `GET /object_info` to check registered node classes. Exit code is `1` if `--workflow` (or `--nodes`) specifies any node missing from `/object_info`.
2. **Dry-run (`--dry-run`):** Parses the JSON workflow, applies `--set` overrides, validates every node (`class_type`, `inputs`), verifies every link `["node_id", slot]` targets an existing node with no cycles, and prints the resulting API JSON to `stdout` without touching the network.
3. **Live execution:**
   - Uploads `--input` via `POST /upload/image` (`multipart/form-data`, `type=input`, `overwrite=true`) and injects the returned filename into `VHS_LoadVideo` / `LoadVideo` / `LoadImage` (or `--input-node`).
   - Queues `POST /prompt` with `{"prompt": <workflow>, "client_id": <uuid>}`.
   - Polls `GET /history/{prompt_id}` until outputs appear or an error status is reported.
   - Downloads media via `GET /view?filename=...&subfolder=...&type=...` and writes to `--output`.
