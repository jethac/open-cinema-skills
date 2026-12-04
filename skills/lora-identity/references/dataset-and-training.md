# LoRA Identity Dataset Curation & Training Guide

A complete reference for curating open-weights character/person datasets, writing non-leaky captions, selecting trigger tokens, and tuning `ai-toolkit` hyperparameters across 16 GB consumer GPUs and 128 GB unified-memory workstations.

---

## 1. Dataset Curation (15–25 Photos)

### Quantity & Balance
- **Target count:** **15–25 images** for general-purpose cinematic identity LoRAs (12 minimum if variety is high; avoid >35 unless training multiple distinct eras/outfits, as redundancy slows convergence and increases overfitting).
- **Avoid studio-only clones:** Ten nearly identical headshots from one indoor shoot with one key light and one shirt teach the LoRA that *the shirt, backdrop, and softbox* are part of the character's identity. Force diversity across locations, focal lengths, and light temperatures.

### Required Variety Matrix
Aim to cover every bucket across your 15–25 images:

| Axis | Target Coverage | Why It Matters |
| :--- | :--- | :--- |
| **Angles** | 5–6 front/near-front, 6–8 3/4 left & right, 2–3 near-profile, 2–3 slight high/low camera tilts | Prevents "2D billboard" face lock where side views snap back toward front-facing geometry |
| **Lighting** | Overcast daylight, hard sunlight/rim light, warm tungsten indoor, cool window/shade, dim evening practicals | Ensures the LoRA adapts naturally to film lighting instead of baking flat studio fill onto skin |
| **Expressions** | Neutral resting, subtle smile, wide smile/laugh, mid-speech, serious/furrowed brow | Prevents frozen expression bias ("smiling in a tragic scene") |
| **Framing** | 4–5 tight headshots, 6–8 head-and-shoulders, 4–5 waist-up / 3/4 medium, 2–4 full-body shots | Teaches body proportions, posture, and silhouette—not just a floating head |
| **Wardrobe & Hair** | At least 3–5 distinct outfits and hair states (down, tied back, damp/windswept if relevant) | Separates the person's identity from clothing and styling |

### Technical Quality & Rejection Criteria
- **Resolution:** `>= 768px` on the shortest edge (`>= 1024px` ideal). Never upscale blurry thumbnails with AI before training—synthetic sharpening bakes plastic skin artifacts into the LoRA.
- **Aspect ratio:** Keep training photos within reasonable photographic ratios (`0.45` to `2.2` width/height). Extreme panoramas or tall screenshots distort aspect buckets.
- **Clarity:** Eyes and facial landmarks must be sharp and unoccluded.
- **Strict exclusions:**
  - Group shots or background bystanders in sharp focus (causes identity bleeding).
  - Sunglasses, heavy costume masks, or hats casting deep shadow across the eyes.
  - Heavy beauty filters, extreme HDR tone-mapping, or color-graded memes/text overlays.
  - Burst-mode duplicates (keep only the sharpest single frame from a burst).
- **Metadata hygiene:** Smartphone HEIC/JPEG files often carry multi-megabyte EXIF thumbnails, orientation tags, or proprietary ICC color profiles that trigger loader orientation bugs or color shifts. Always strip metadata (`-map_metadata -1`) and bake pixel orientation before training. `prepare_lora_dataset.py` performs this automatically with `ffmpeg`.

---

## 2. Trigger Token & Class Word Strategy

### Choosing a Trigger Token
Pick a **rare, non-dictionary token** that does not collide with common English words, celebrities, or visual concepts in the base model's text encoder (T5-XXL, CLIP-L, or Qwen-VL):
- **Good:** `k7m_elena`, `ohwx_marcus`, `v9r_sora`, `z4t_harbor_lead`
- **Avoid:** `elena` (collides with real people/celebrities), `woman` (too generic), `cyberpunk_girl` (pulls stylistic priors), punctuation-heavy tokens like `elena@v2!`.

### Choosing the Class Word (`--class-word`)
Pair the trigger token with a broad anchor noun so the model preserves human/character anatomy from the base prior:
- `person` — best default for realistic human actors across genders/ages without imposing rigid gender stereotypes, or `woman` / `man` when strict anatomical grounding helps.
- `character` — best for stylized, 3D, anime, or non-photorealistic cast members.

Pattern at the start of every caption:
```text
<trigger> <class_word>, <framing>, <subject pose & expression>, <wardrobe>, <setting>, <lighting & camera>
```

---

## 3. Captioning Strategy (Preventing Identity Leakage)

The golden rule of LoRA captioning: **caption what varies; omit what stays constant.**

- **DO caption:** camera framing (`medium close-up`, `full body shot`), gaze/angle (`three-quarter profile facing left`, `looking slightly off-camera`), expression (`calm neutral expression`, `laughing with eyes crinkled`), wardrobe (`olive waxed canvas jacket over heather grey crewneck`), hair variation (`hair tied in a loose low bun`), background (`rain-slicked urban sidewalk at dusk`), and lighting (`warm tungsten streetlamp key light from camera right`).
- **DO NOT caption:** permanent facial structure, eye color, skin tone, freckles/scars you want locked, or recurring signature features unless they vary across shots. Whatever you *leave out* of the caption is forced into `<trigger> <class_word>`.
- **Keep captions concise and natural:** 15–35 words in plain descriptive prose. Avoid quality-tag spam (`masterpiece, 8k, ultra detailed, photorealistic`)—modern rectified-flow models (Flux, Wan, Qwen-Image) respond far better to clean photographic descriptions.

**Example caption (`001.txt`):**
```text
k7m_elena person, head-and-shoulders three-quarter portrait facing right, subtle focused expression, wearing a damp charcoal wool coat over a dark knit sweater, standing beside a misty timber dock, overcast cool daylight, shallow depth of field.
```

---

## 4. Model Targets (`Flux`, `Wan`, `Qwen-Image`)

| Base Model | Typical Repo / Checkpoint | Native Resolution | Notes for Identity LoRA |
| :--- | :--- | :--- | :--- |
| **Flux.1-dev** | `black-forest-labs/FLUX.1-dev` | `1024` (multi-bucket `768`/`1024`) | Gold standard for photorealistic still keyframes; train `linear` rank `16–32`, `lr: 1e-4` (AdamW) or `2e-4` (AdamW8bit), `1500–2500` steps. |
| **Wan 2.1 / 2.2 (14B)** | `Wan-AI/Wan2.1-T2V-14B-Diffusers` / `Wan2.1-I2V-14B-480P` | `512`–`768` (or `480p`/`720p` buckets) | Still-image identity datasets train Wan cleanly when paired with `1024` or `768` spatial buckets; keep `lr` conservative (`5e-5` to `1e-4`), rank `16–32`, `1000–1800` steps to preserve motion priors. |
| **Qwen-Image** | `Qwen/Qwen-Image` | `1024` (multi-bucket `768`/`1024`) | Strong prompt adherence and typography/wardrobe separation; use `bf16` on 128 GB unified systems or FP8/NF4 quantization on 16 GB cards, rank `16–32`, `1200–2000` steps. |

---

## 5. Hardware Profiles & Hyperparameters (`ai-toolkit`)

### `16gb-vram` (Consumer RTX 4060 Ti 16 GB / 4070 Ti Super / 4080 / 5080)
- **Quantization:** `quantize: true`, `quantize_te: true` (FP8/NF4 base + text encoder).
- **Memory flags:** `low_vram: true`, `gradient_checkpointing: true`, `cache_latents_to_disk: true`.
- **Batching:** `batch_size: 1`, `gradient_accumulation_steps: 4` (effective batch = 4).
- **Optimizer:** `adamw8bit`, `lr: 1e-4` (Flux/Qwen) or `8e-5` (Wan), `linear_alpha == linear` (`16`).
- **Resolution buckets:** `[512, 768, 1024]` (drop `1024` if training Wan 14B on 16 GB).

### `dgx-spark-128gb` (NVIDIA Grace-Blackwell GB10, 128 GB Unified Memory)
- **Quantization:** `quantize: false`, `quantize_te: false` (native `bf16` throughout; preserves subtle skin/pore micro-contrast).
- **Memory flags:** `low_vram: false`, zero CPU offload, `gradient_checkpointing: false` for Flux/Qwen (`true` optional for Wan 14B multi-frame).
- **Batching:** `batch_size: 4`, `gradient_accumulation_steps: 1` (fast unified-memory throughput).
- **Optimizer:** `adamw` (`bf16`), `lr: 1e-4`, LoRA rank `linear: 32`, `linear_alpha: 32`.
- **Resolution buckets:** `[768, 1024, 1280]` for crisp 1K+ keyframe detail.

### `strix-halo-128gb` (AMD Ryzen AI Max+ 395 / Strix Halo, 128 GB Unified Memory / ROCm)
- **Environment notes:** Linux ROCm 6.3+ (or PyTorch ROCm nightly for gfx1151). Avoid CUDA-only `bitsandbytes` (`adamw8bit`) and use native PyTorch `adamw` in `bf16`. Set `PYTORCH_HIP_ALLOC_CONF=expandable_segments:True` (and `HSA_OVERRIDE_GFX_VERSION` only if required by your kernel/ROCm build).
- **Quantization:** `quantize: false`, `quantize_te: false` (`dtype: bf16`).
- **Memory flags:** `low_vram: false`, zero CPU offload, `gradient_checkpointing: true` (keeps unified memory pressure predictable during high-res attention).
- **Batching:** `batch_size: 2`, `gradient_accumulation_steps: 2` (effective batch = 4).
- **Optimizer:** `adamw`, `lr: 1e-4`, LoRA rank `linear: 32`, `linear_alpha: 32`.
- **Resolution buckets:** `[768, 1024]`.

---

## 6. Checkpoint Evaluation & Anti-Overfitting Checklist

1. **Save every 250 steps** (`save_every: 250`). Identity LoRAs often peak around **1200–1750 steps** (Flux) or **800–1400 steps** (Wan) before background/expression lock-in creeps in.
2. **Run a 3-probe validation grid** on each checkpoint:
   - *Close-up neutral:* `<trigger> <class_word>, tight 85mm close-up portrait, neutral expression, harsh side tungsten key light`
   - *Full-body action:* `<trigger> <class_word>, wide 35mm full-body shot running across a rain-slicked street at dusk, motion blur`
   - *Wardrobe override:* `<trigger> <class_word>, wearing a bright orange high-visibility rain parka and dark utility trousers, overcast forest`
3. **Diagnosis:**
   - **Face drifts / looks generic:** Under-trained (advance checkpoint, verify captions aren't leaking facial features, or raise LoRA weight from `0.8` to `0.95`).
   - **Wardrobe or studio background refuses to change:** Over-trained or dataset lacked variety (step back 250–500 steps, drop LoRA weight to `0.70–0.80`, or purge duplicate-setting photos and retrain).
   - **Plastic / waxy skin:** Over-trained or trained on upscaled/filtered inputs (step back checkpoint, use native `bf16` instead of heavy quantization where possible).
