# Caption Styles & Typography Reference

Practical subtitle standards and ready-to-use `ffmpeg` `force_style` presets for `16:9` trailers, documentary/devlog cuts, and `9:16` vertical social exports.

---

## 1. Line Length, Wrapping, and Reading Speed

- **Maximum Characters Per Line (`CPL`):**
  - `16:9` cinema & devlog: **`<= 42` characters per line** (`--max-chars 42`).
  - `9:16` vertical social cuts: **`<= 32–36` characters per line** (`--max-chars 34`) to stay clear of left/right engagement icons and narrow portrait edges.
- **Maximum Lines Per Cue:** **2 lines** (`1–2` lines ideal; avoid 3+ line walls of text). Prefer balanced two-line wraps split on punctuation or clause boundaries rather than one 41-character line plus one orphan word.
- **Reading Speed:**
  - Target **15–17 characters per second** (roughly **2.2–2.5 words/sec**, matching MiniMax H3's `<= floor(2.5 * U)` speech density rule).
  - Minimum cue hold: **`1.0–1.2s`** (even for 2-word lines) so the eye can register the text without flashing.
  - Maximum single-cue hold: **`6.0s`**.
- **Shot-Cut Hygiene:** Never let a dialogue cue bleed across a hard visual cut (`[Shot k] At 00:SS.mmm`) unless the speaker continues directly in off-screen voiceover across the edit.

---

## 2. Safe-Zone Margins (`16:9` vs `9:16`)

Note that `libass` evaluates `force_style` `FontSize`, `MarginV`, `MarginL`, and `MarginR` against a virtual `PlayResX=384, PlayResY=288` coordinate grid when rendering plain `.srt` files.

| Format | Aspect | Target Safe Area | `libass` Margin Guidance | HUD Clearance Note |
|---|---|---|---|---|
| **Trailer / Film** | `16:9` | Bottom 8–10% (`~90%` title-safe), 8–10% side margins | `MarginV=24`, `MarginL=36`, `MarginR=36` | On `gameplay` shots, keep `Alignment=2` (bottom-center) or lift `MarginV=34` if the bottom-left HUD strip is wide. |
| **Devlog / Guide** | `16:9` | Bottom 10% (`MarginV=22–28`) | `MarginV=24`, `MarginL=32`, `MarginR=32` | Use opaque/translucent box (`BorderStyle=3`) when burning over bright UI/code capture. |
| **Vertical Social** | `9:16` | Avoid top `14%` (status bar/header) and bottom `18–22%` (caption/CTA chrome) + right `15%` (like/share stack) | `MarginV=48` (`~17%` up from bottom), `MarginL=28`, `MarginR=34` | `assemble_trailer.py --vertical` lifts the bottom gameplay HUD above `height // 10`; keep vertical captions concise (`<= 34` chars). |

---

## 3. Typography & Color Rules

- **Typeface:** Clean humanist or geometric sans-serif (`Arial`, `Segoe UI`, `Inter`, `Liberation Sans`, `DejaVu Sans`). Avoid thin serifs and condensed light weights—they shimmer under 4:2:0 chroma subsampling (`yuv420p`) and mobile compression.
- **Color (`&HAABBGGRR` ASS hex order!):**
  - Note ASS colors are **Blue-Green-Red**, not RGB:
    - Warm cinema off-white `#F3EFE4` -> `&H00E4EFF3` (or clean cream `&H00F3EFE4` depending on desired tint; pure white is `&H00FFFFFF`, warm amber `#E8C27A` is `&H007AC2E8`).
    - Deep charcoal outline `#090D0F` -> `&H000F0D09`.
    - 50% translucent black backing -> `&H80000000`.
- **Contrast:** Always pair light text with either a `2px` dark outline + `1px` drop shadow (`BorderStyle=1`) or a translucent dark box (`BorderStyle=3`).

---

## 4. `ffmpeg` `force_style` Presets

Escape Windows paths as `D\:/path/to/subs.srt` inside `subtitles='...'`.

### Preset A: Prestige Cinema (`16:9` Trailers & Narrative Cutscenes)
Warm off-white text, crisp dark outline, subtle drop shadow, zero distracting background box.

```text
FontName=Arial,FontSize=17,PrimaryColour=&H00F3EFE4,OutlineColour=&H00090D0F,BackColour=&H64000000,BorderStyle=1,Outline=2,Shadow=1,MarginV=24,MarginL=36,MarginR=36,Alignment=2
```

Example command:
```bash
ffmpeg -y -i master.mp4 \
  -vf "subtitles='D\:/renders/subtitles.srt':force_style='FontName=Arial,FontSize=17,PrimaryColour=&H00F3EFE4,OutlineColour=&H00090D0F,BackColour=&H64000000,BorderStyle=1,Outline=2,Shadow=1,MarginV=24,MarginL=36,MarginR=36,Alignment=2'" \
  -c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p -c:a copy master-cinema-subs.mp4
```

### Preset B: Documentary / Devlog (High-Legibility Translucent Box)
Bright neutral white inside a semi-opaque dark box (`BorderStyle=3`) so captions stay 100% readable over bright snow, daylight exteriors, or dense UI overlays.

```text
FontName=Segoe UI,FontSize=16,Bold=0,PrimaryColour=&H00FFFFFF,OutlineColour=&H880B1012,BackColour=&H880B1012,BorderStyle=3,Outline=5,Shadow=0,MarginV=22,MarginL=32,MarginR=32,Alignment=2
```

Example command:
```bash
ffmpeg -y -i devlog.mp4 \
  -vf "subtitles='D\:/renders/devlog.srt':force_style='FontName=Segoe UI,FontSize=16,Bold=0,PrimaryColour=&H00FFFFFF,OutlineColour=&H880B1012,BackColour=&H880B1012,BorderStyle=3,Outline=5,Shadow=0,MarginV=22,MarginL=32,MarginR=32,Alignment=2'" \
  -c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p -c:a copy devlog-subs.mp4
```

### Preset C: Vertical Social Punch (`9:16` `1080x1920`)
Bold, high-contrast captions lifted into the vertical safe zone (`MarginV=48`) with wider side padding and compact `FontSize=13` so 34–42 character lines never clip or collide with bottom app UI.

```text
FontName=Arial,FontSize=13,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00090D0F,BackColour=&H78000000,BorderStyle=1,Outline=2.5,Shadow=1,MarginV=48,MarginL=28,MarginR=34,Alignment=2
```

Example command:
```bash
ffmpeg -y -i social-vertical.mp4 \
  -vf "subtitles='D\:/renders/social.srt':force_style='FontName=Arial,FontSize=13,Bold=1,PrimaryColour=&H00FFFFFF,OutlineColour=&H00090D0F,BackColour=&H78000000,BorderStyle=1,Outline=2.5,Shadow=1,MarginV=48,MarginL=28,MarginR=34,Alignment=2'" \
  -c:v libx264 -preset medium -crf 18 -pix_fmt yuv420p -c:a copy social-vertical-subs.mp4
```
