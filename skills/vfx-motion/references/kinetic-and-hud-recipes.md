# Kinetic Typography, Lower-Third & HUD Callout Recipes

An open, Apache/MIT-clean reference for code-to-motion graphics rendered via `ffmpeg` filtergraphs or HTML/CSS frame capture (`scripts/render_motion_gfx.py`).

---

## 1. Color Themes (`--theme`)

| Theme | Primary Text | Accent / Bar | Panel Fill | Best Used For |
|---|---|---|---|---|
| **amber** | `#F3EFE4` | `#E9C46A` | `rgba(11,16,18,0.84)` | Prestige trailers, warm narrative titles, farm/noir HUDs |
| **cyan** | `#E8F7FF` | `#38BDF8` | `rgba(8,18,28,0.86)` | Tactical ops, sci-fi telemetry, breach/recon callouts |
| **emerald** | `#ECFDF5` | `#34D399` | `rgba(6,20,16,0.84)` | Economy/resource counters, stamina/status, positive deltas |
| **noir** | `#F8FAFC` | `#E11D48` | `rgba(10,10,12,0.90)` | Crime/thriller lower-thirds, classified dossiers, danger alerts |

---

## 2. Subcommand Recipes

### A. `kinetic-title` — Bold Kinetic Typography Card or Overlay
Generates an animated title card (solid dark background or transparent alpha ProRes4444 / HTML animation) with staggered slide-in + fade-out.
- **Kicker:** Small tracked uppercase eyebrow above the headline (`14–20px` equiv).
- **Headline:** High-impact display title (`52–76px` equiv at 1080p) with subtle upward ease-in (`y` offset over `0.45s`).
- **Subtitle:** Secondary tagline below the divider rule.
- **Renderers:**
  - `ffmpeg` (default): Fast native `drawbox` + `drawtext` + `fade` filtergraph, zero browser overhead.
  - `html`: Emits a self-contained CSS-animated HTML slate (and optionally captures frames via Playwright -> `ffmpeg` MP4/ProRes4444).

### B. `lower-third` — Broadcast & Documentary Name/Title Bar
Places an animated accent bar + two-line name/role plate in the lower-left safe zone (`x = 6%`, `y = 80%`).
- Can render standalone (`--output lt.mp4`) or composite directly onto `--input-video`.
- Safe margins: respects `10%` title-safe inset for 16:9 (`1920x1080`, `1280x720`) and 9:16 (`1080x1920`).

### C. `callout-hud` — Telemetry / Data Callout Card
Compact corner or floating HUD box displaying `--label`, `--value`, and optional `--metric` (e.g., `LABEL: "STAMINA"`, `VALUE: "94%"`, `METRIC: "+12 RECOVERY"`).
- Positions: `top-left`, `top-right`, `bottom-left`, `bottom-right`.
- Includes an animated accent edge bar and crisp monospace readout.

### D. `composite` — Timed Overlay Compositor
Composites any generated motion-graphic clip (or PNG/WebM/ProRes4444 overlay) onto a base video between `--start` and `--end` seconds with `--opacity` (`0.0–1.0`) and `--blend` (`normal`, `screen`, `addition`, `overlay`).

---

## 3. Timing & Safe-Zone Guidelines

- **Minimum Read Time:** `2.5s` for short callouts, `3.5s–4.5s` for two-line lower-thirds or title cards.
- **Fade Envelopes:** `0.35s` ease-in, `0.35s` fade-out keeps cuts clean without jarring pops.
- **Audio Sync:** Land the kinetic title impact frame (`t = 0.25s`) on a downbeat, riser hit, or percussive Foley transient.
