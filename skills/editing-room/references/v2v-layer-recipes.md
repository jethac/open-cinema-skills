# V2V Layer Recipes & Stacking Rules

Concrete recipes for all 8 operations in `scripts/editing_room.py`, grounded in **MiniMax H3 Full-Reference** (`<Video 1>` + optional `<Picture 1>`) and **ComfyUI Post-Production** (`scripts/comfy_runner.py`).

---

## 1. Canonical Layer-Stacking Order

When a single shot needs multiple edits, always append layers in this order so downstream passes inherit stable geometry and clean edges:

1. **Geometry / Camera** — `change_angle`, `move_camera`, `reframe`
2. **Subject / Environment** — `swap_person`, `change_location`
3. **Lighting & Atmosphere** — `relight`
4. **Cleanup & Rig Removal** — `inpaint`
5. **Temporal Upscaling & Finishing** — `upscale`

Why this order works:
- Changing camera angle or trajectory *after* relighting or upscaling wastes compute and breaks light direction across parallax.
- Running `inpaint` *after* `swap_person`/`relight` cleans up any stray props or artifacts before `upscale` locks crisp 1080p/4K micro-detail.

---

## 2. Prompting Principle for `<Video 1>` Conditioning

Every `backend: "api"` layer compiles a 6-section MiniMax H3 Full-Reference prompt (`subject_definitions`, `summary`, `retention_analysis`, `detailed_description`, `overall_soundscape`, `non_diegetic_music`). Write your `--prompt` instruction as a **surgical delta**:

1. **Name the exact attribute to change** (subject identity, camera angle, location, or lighting).
2. **Lock what must NOT change** (blocking path, timing, facial timing, existing props, background layout).
3. **Use only legal camera qualifiers:** `small` or `large` amplitude; `slow` or `fast` speed. Never write `medium amplitude` or `medium speed`.

---

## 3. Recipes for All 8 Operations

### 1) `swap_person` (`backend: api`)
Replace a performer while keeping motion path, body timing, camera framing, and scene lighting identical to `<Video 1>`.
- **Recommended `--ref`:** Character turnaround sheet or in-scene hero still (`<Picture 1>`).
- **Prompt recipe:**
  > Replace the foreground courier in `<Video 1>` with the character from `<Picture 1>` (weathered olive waxed jacket, short dark hair, canvas satchel), matching the exact walk cadence, head turn timing, and warm sodium-lamp rim light of `<Video 1>`. Keep the wet asphalt street, storefront windows, and camera framing unchanged.

### 2) `change_angle` (`backend: api`)
Re-shoot the exact beat from a new camera setup while preserving blocking, wardrobe, and environment layout.
- **Prompt recipe:**
  > Re-render the action in `<Video 1>` from a low three-quarter over-the-shoulder angle behind the standing guard, looking toward the protagonist across the rain-slicked courtyard. Preserve the exact hand gesture timing, wardrobe, architectural proportions, and overcast twilight lighting of `<Video 1>`.

### 3) `change_location` (`backend: api`)
Transplant the foreground subject's motion and performance into a new environment.
- **Recommended `--ref`:** Target environment hero plate (`<Picture 1>`).
- **Prompt recipe:**
  > Keep the foreground protagonist's exact stride, posture, expression timing, and dark wool coat from `<Video 1>`, and transplant the scene into the cedar-timbered mountain workshop shown in `<Picture 1>` with soft overcast daylight entering from tall side windows and sawdust floating in the air.

### 4) `move_camera` (`backend: api`)
Add or revise continuous camera motion on an otherwise static or differently tracked shot.
- **Prompt recipe:**
  > Preserve the seated subject's exact head movement, dialogue pacing, and interior diner lighting from `<Video 1>`, while executing a slow, small-amplitude dolly push-in toward a tight medium close-up over the full shot duration without warping tabletop props.

### 5) `relight` (`backend: comfy` or `api`)
Match key-light direction and color temperature to neighboring cuts.
- **ComfyUI path (`video_relight.json`):** `editing_room.py` automatically maps `--prompt` to node `4.text` (positive prompt) and syncs source width, height, and fps on nodes `6` and `12`.
  - **Prompt recipe:**
    > `warm amber sunset rim light from camera right, deep cool teal shadow fill, natural skin texture, filmic contrast`
  - **Optional manual tuning via `comfy_runner.py`:** adjust `6.light_position` (`Left Light`, `Right Light`, `Top Light`) and `10.denoise` (`0.40–0.55` to prevent temporal flicker).
- **API fallback (`--backend api`):**
  > Keep all blocking, camera motion, wardrobe, and set geometry from `<Video 1>` locked; shift lighting to warm amber key light from camera right with cool blue-slate fill in the background shadows.

### 6) `inpaint` (`backend: comfy` or `api`)
Remove boom mics, safety cables, modern signage, or stray props.
- **ComfyUI path (`video_inpaint_remove.json`):** Uses SAM2 + ProPainter optical-flow propagation. Pass positive target pixel coordinates as JSON in `--prompt`:
  - **Prompt recipe:**
    > `[{"x": 920, "y": 140}]`
  - `editing_room.py` forwards coordinate JSON arrays to `3.coordinates_positive` and syncs source `width`, `height`, and `frame_rate`.
- **API fallback (`--backend api`):**
  > Remove the overhead microphone boom in the upper-right corner of `<Video 1>` and seamlessly fill with the surrounding timber ceiling planks while keeping all subject motion, lighting, and camera movement untouched.

### 7) `upscale` (`backend: comfy` or `api`)
Temporal diffusion upscaling (`SeedVR2`) with LAB color correction.
- **ComfyUI path (`seedvr2_upscale.json`):** Defaults to `2160` (4K). Mention `1080` or `4k` in `--prompt` to select target resolution automatically:
  - **Prompt recipe (1080p):** `Upscale shot cleanly to 1080p preserving grain and LAB color.`
  - **Prompt recipe (4K):** `Upscale shot cleanly to 4k preserving natural texture and edges.`
  - Note: On 16 GB VRAM GPUs, run `comfy_runner.py` directly with `--set 4.batch_size=5 --set 4.offload_device=cpu` if needed; on 128 GB unified-memory systems, disable offload with `--set 2.offload_device=none --set 3.offload_device=none --set 4.offload_device=none`.

### 8) `reframe` (`backend: api`)
Adapt shot composition or aspect ratio (e.g., expanding headroom or adapting `16:9` action into `9:16`) without cutting off key gestures.
- **Prompt recipe:**
  > Reframe `<Video 1>` into a balanced medium-wide composition with generous headroom above the speaker and centered eye-line tracking, preserving exact facial performance, wardrobe, props, and ambient lighting without edge distortion.
