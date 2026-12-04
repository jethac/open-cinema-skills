---
name: vfx-motion
description: "Code-to-motion graphics and VFX overlays: generate kinetic typography cards, broadcast lower-thirds, telemetry HUD callouts, and timed video composites using ffmpeg or HTML-to-video."
---

# VFX & Code-to-Motion Graphics

Generate crisp, resolution-independent **kinetic titles**, **lower-thirds**, **data/telemetry HUD callouts**, and **timed video composites** without proprietary SaaS motion tools.

Read [kinetic-and-hud-recipes.md](references/kinetic-and-hud-recipes.md) for theme palettes, safe zones, and timing conventions.

---

## 1. CLI Quick Reference (`scripts/render_motion_gfx.py`)

### Kinetic Title Card
```bash
python scripts/render_motion_gfx.py kinetic-title \
  --kicker "SPRING, YEAR 1" \
  --headline "CEDAR VALLEY" \
  --subtitle "IN-ENGINE TARGET FOOTAGE" \
  --theme amber --duration 4.0 --size 1280x720 \
  --output title.mp4
```
Add `--renderer html` to generate a self-contained CSS-animated HTML slate (`--output title.html`) or capture it via Playwright into MP4/ProRes4444 (`--output title.mov --transparent`).

### Broadcast Lower-Third
```bash
python scripts/render_motion_gfx.py lower-third \
  --name "ELENA VANCE" \
  --title "LEAD SYSTEMS ARCHITECT" \
  --theme cyan --duration 4.5 \
  --input-video scene.mp4 --output scene_lt.mp4
```
Omit `--input-video` to render a standalone lower-third clip (or pass `--transparent` for ProRes 4444 alpha).

### Data / Telemetry Callout HUD
```bash
python scripts/render_motion_gfx.py callout-hud \
  --label "THREAT LEVEL" --value "ELEVATED" --metric "SECTOR 04" \
  --position top-right --theme noir --duration 5.0 \
  --input-video gameplay.mp4 --output gameplay_hud.mp4
```

### Timed Composite Overlay
```bash
python scripts/render_motion_gfx.py composite \
  --base-video main.mp4 --overlay gfx.mov \
  --start 2.0 --end 6.5 --opacity 0.92 --blend normal \
  --output final.mp4
```

---

## 2. Dry-Run & Verification

Every subcommand supports `--dry-run`, which prints the exact `ffmpeg` filtergraph and command without executing it — ideal for CI pipelines and inspecting filter expressions before rendering.
