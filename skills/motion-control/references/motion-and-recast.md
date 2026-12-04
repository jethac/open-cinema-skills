# Motion Control & Recast — Architecture, Workflows, and Framing Guide

Technical reference for `scripts/motion_transfer.py` and the ComfyUI workflows in `skills/motion-control/workflows/`.

---

## 1. Execution Backends Comparison

| Mode / Backend | Engine | Best For | Key Inputs |
| :--- | :--- | :--- | :--- |
| `drive --backend api` | Hosted `/v1/videos` (`full-reference`) | High-detail character consistency with scene lighting & foley audio | `reference_images` (`character_plate`) + `reference_videos` (`motion_clip`) |
| `drive --backend comfy` | `DWPreprocessor` + `MimicMotion` | Deterministic local 2D skeletal pose alignment (body + hands + face) | `workflows/mimicmotion_pose_drive.json` |
| `recast --backend api` | Hosted `/v1/videos` (`full-reference`) | Photorealistic V2V actor replacement keeping set & camera intact | `reference_videos` (`source_video`) + `reference_images` (`target_character`) |
| `recast --backend comfy` | `SAM2` + `Wan 2.2 VACE 14B` | Local masked video inpaint/swap with strict temporal & background lock | `workflows/wan22_vace_recast.json` |

---

## 2. ComfyUI Custom Node Requirements & Checkpoints

### A. `workflows/mimicmotion_pose_drive.json`
Required custom node packs in `ComfyUI/custom_nodes/`:
- `comfyui_controlnet_aux` (`DWPreprocessor` with `yolox_l.onnx` + `dw-ll_ucoco_384.onnx`)
- `ComfyUI-MimicMotionWrapper` (`DownloadAndLoadMimicMotionModel`, `MimicMotionGetPoses`, `MimicMotionSampler`, `MimicMotionDecode`)
- `ComfyUI-VideoHelperSuite` (`VHS_LoadVideo`, `VHS_VideoCombine`)

Placeholder tokens patched by `motion_transfer.py`:
- `__PORTRAIT_IMAGE__` -> Node `1` (`LoadImage.inputs.image`)
- `__DRIVING_VIDEO__` -> Node `2` (`VHS_LoadVideo.inputs.video`)
- `__OUTPUT_PREFIX__` -> Node `8` (`VHS_VideoCombine.inputs.filename_prefix`)

### B. `workflows/wan22_vace_recast.json`
Required custom node packs & checkpoints:
- `ComfyUI-segment-anything-2` (`DownloadAndLoadSAM2Model`, `Sam2Segmentation` — `sam2.1_hiera_base_plus.safetensors`)
- Core ComfyUI Wan nodes (`UNETLoader` -> `wan2.2_vace_14B_fp16.safetensors`, `CLIPLoader` -> `umt5_xxl_fp8_e4m3fn_scaled.safetensors`, `VAELoader` -> `wan_2.1_vae.safetensors`, `WanVaceToVideo`)
- `ComfyUI-VideoHelperSuite` (`VHS_LoadVideo`, `VHS_VideoCombine`)

Placeholder tokens patched by `motion_transfer.py`:
- `__DRIVING_VIDEO__` -> Node `1` (`VHS_LoadVideo.inputs.video`)
- `__PORTRAIT_IMAGE__` -> Node `2` (`LoadImage.inputs.image`)
- `__OUTPUT_PREFIX__` -> Node `13` (`VHS_VideoCombine.inputs.filename_prefix`)

Note: `motion_transfer.py` automatically snaps `WanVaceToVideo.inputs.length` to the required `4k + 1` frame cadence (e.g., `81` frames at `24 fps` for ~3.3s, `121` frames for ~5.0s).

---

## 3. Framing & Proportion Checklist

1. **Same Camera Distance:** Never drive a tight head-and-shoulders plate with a wide full-body dance video. Crop/pad the driving clip or generate a matching full-body character plate first.
2. **Neutral Start Pose:** Static character plates with arms slightly relaxed at the sides (`A-pose` or natural standing stance) adapt more cleanly to `MimicMotionGetPoses` than extreme foreshortened poses.
3. **Recast Mask Accuracy:** If `--source-video` has overlapping foreground props or multiple actors, inspect frame 0 and pass `--subject-coords '[{"x": X, "y": Y}]'` pointing at the torso of the performer to swap.
4. **H3 Qualifier Hygiene:** Any custom `--prompt` passed to `--backend api` or `--emit-editing-room-layer` is automatically sanitized against forbidden camera qualifiers (`medium amplitude` / `medium speed`) to stay compliant with `scripts/validate_manifest.py`.

---

## 4. Integrating Recast with Open Editing Room (`scripts/editing_room.py`)

When recasting a single cut inside a multi-shot film:

1. Split the source cut with `scripts/editing_room.py split ...`.
2. Generate the layer command or JSON via `motion_transfer.py recast --emit-editing-room-layer`.
3. Run the emitted `add-layer` command to append a reversible `swap_person` layer onto `edit_session.json`.
4. Render only that shot (`editing_room.py render edit_session/edit_session.json --shots shot_003`) and reassemble (`editing_room.py reassemble ...`).
