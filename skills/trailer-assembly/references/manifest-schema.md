# Production Manifest Schema (`manifest.json`)

Every multi-minute film or trailer is driven by a single version-controlled `manifest.json`.

```json
{
  "project": "Example Game Reveal Trailer",
  "target_duration_sec": 300,
  "min_gameplay_ratio": 0.667,
  "defaults": {
    "model": "minimax-h3",
    "resolution": "768p",
    "aspect_ratio": "16:9",
    "fps": 24,
    "output_size": "1280x720",
    "gameplay_hud_enabled": true,
    "simulated_gameplay_badge": true
  },
  "assets": {
    "plate_id": "relative/or/absolute/path/to/image.jpg"
  },
  "shots": [
    {
      "id": "s01",
      "act": 1,
      "title": "6:00 AM Rain Dawn",
      "category": "cinematic",
      "duration_sec": 12,
      "mode": "i2va",
      "first_frame": "plate_id",
      "last_frame": null,
      "reference_images": ["char_sheet_id"],
      "chain_from": null,
      "hud": null,
      "title_card": null,
      "prompt": "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n\nintegrated_multimodal_description: [Shot 1] ...\n\noverall_soundscape: ...\n\nnon_diegetic_music: ..."
    }
  ]
}
```

## Field Rules
- `category`: One of `"gameplay"`, `"cinematic"`, or `"title_card"`.
- `mode`: One of `"t2va"`, `"i2va"`, `"fl2va"`, `"l2va"`, `"full-reference"`, or `"local"` (for `title_card` clips rendered directly by `ffmpeg`).
- `duration_sec`: Integer `4..15` for MiniMax H3 clips; any positive integer for local `title_card` clips.
- `first_frame` / `last_frame` / `reference_images`: Keys into `assets` OR direct file paths (resolved relative to the manifest directory).
- `chain_from`: Optional shot ID whose final frame is extracted and used as this shot's `first_frame` at render time.
- `hud`: Optional object on `gameplay` shots:
  ```json
  {
    "day_time": "SPRING DAY 04  06:10 AM  RAIN",
    "location": "CEDAR VALLEY FARMSTEAD",
    "clean_cash": "$1,420",
    "offbook_cash": "$0",
    "status": "STAMINA 92%  |  HOE EQUIPPED",
    "objective": "Till & water south field before 10:00 AM"
  }
  ```
- `title_card`: Required object on `title_card` shots:
  ```json
  {
    "headline": "CEDAR VALLEY",
    "subtitle": "BUILD THE VALLEY. REVEAL THE STORY.",
    "bg_color": "0x0B1012"
  }
  ```
