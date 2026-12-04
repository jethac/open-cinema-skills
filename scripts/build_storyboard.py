#!/usr/bin/env python3
"""Build a printable, self-contained HTML Storyboard Studio board from a manifest.json or beat script."""

from __future__ import annotations

import argparse
import base64
import html
import json
import mimetypes
import os
import re
import sys
from pathlib import Path
from typing import Any

EMOTION_WHEEL: list[tuple[str, str]] = [
    ("Tension", "#E07A5F"),
    ("Wonder", "#F2CC8F"),
    ("Melancholy", "#6B8CAE"),
    ("Triumph", "#E9C46A"),
    ("Dread", "#9B5DE5"),
    ("Intimacy", "#E5989B"),
    ("Chaos", "#E63946"),
    ("Serenity", "#81B29A"),
]
EMOTION_COLORS: dict[str, str] = dict(EMOTION_WHEEL)

DIALOGUE_RE = re.compile(r"<d>(?:\[[^\]]+\]\s*)?(.*?)</d>", re.DOTALL)
SHOT_SPLIT_RE = re.compile(r"(\[Shot\s+\d+\](?:\s+At\s+\d{2}:\d{2}\.\d{3})?)")


def resolve_asset_path(manifest_dir: Path, assets: dict[str, str], ref: str) -> Path | None:
    if not ref:
        return None
    raw = assets.get(ref, ref)
    p = Path(raw)
    if not p.is_absolute():
        p = (manifest_dir / p).resolve()
    return p


def image_src_for_html(
    img_path: Path | None,
    output_dir: Path,
    embed: bool,
) -> str | None:
    if img_path is None or not img_path.exists() or not img_path.is_file():
        return None
    if embed:
        mime, _ = mimetypes.guess_type(str(img_path))
        mime = mime or "image/jpeg"
        data = base64.b64encode(img_path.read_bytes()).decode("ascii")
        return f"data:{mime};base64,{data}"
    try:
        rel = os.path.relpath(img_path, output_dir)
        return Path(rel).as_posix()
    except ValueError:
        # Different Windows drives: fall back to file:// URI
        return img_path.resolve().as_uri()


def parse_script_to_manifest(script_path: Path, project_title: str | None = None) -> dict[str, Any]:
    """Scaffold a manifest.json dict from a plain-text script or beat list."""
    lines = script_path.read_text(encoding="utf-8").splitlines()
    title = project_title or script_path.stem.replace("-", " ").replace("_", " ").title()
    current_act = 1
    shots: list[dict[str, Any]] = []
    idx = 0

    act_re = re.compile(r"^ACT\s+(\d+)\s*[:\-]?\s*(.*)$", re.IGNORECASE)
    tag_re = re.compile(
        r"^\[(gameplay|cinematic|title|title_card)\s*(\d+)?s?\]\s*(.+)$",
        re.IGNORECASE,
    )

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        act_m = act_re.match(line)
        if act_m:
            current_act = int(act_m.group(1))
            continue

        idx += 1
        sid = f"s{idx:02d}"
        tag_m = tag_re.match(line)
        if tag_m:
            raw_cat = tag_m.group(1).lower()
            cat = "title_card" if raw_cat in ("title", "title_card") else raw_cat
            dur = int(tag_m.group(2)) if tag_m.group(2) else (4 if cat == "title_card" else 8)
            rest = tag_m.group(3).strip()
        else:
            cat = "cinematic"
            dur = 8
            rest = line

        if "|" in rest:
            beat_title, beat_desc = [part.strip() for part in rest.split("|", 1)]
        else:
            beat_title, beat_desc = rest, rest

        if cat == "title_card":
            shots.append(
                {
                    "id": sid,
                    "act": current_act,
                    "title": beat_title,
                    "category": "title_card",
                    "duration_sec": dur,
                    "mode": "local",
                    "title_card": {
                        "kicker": f"ACT {current_act}",
                        "headline": beat_title.upper(),
                        "subtitle": beat_desc if beat_desc != beat_title else "",
                        "bg_color": "0x0B1012",
                    },
                }
            )
        elif cat == "gameplay":
            shots.append(
                {
                    "id": sid,
                    "act": current_act,
                    "title": beat_title,
                    "category": "gameplay",
                    "duration_sec": max(4, min(15, dur)),
                    "mode": "i2va",
                    "prompt": (
                        f"integrated_multimodal_description: [Shot 1] Continuous unbroken high elevated "
                        f"three-quarter isometric 3D gameplay tracking shot with small amplitude at slow speed, "
                        f"zero cuts, and zero close-ups. {beat_desc}"
                    ),
                }
            )
        else:
            shots.append(
                {
                    "id": sid,
                    "act": current_act,
                    "title": beat_title,
                    "category": "cinematic",
                    "duration_sec": max(4, min(15, dur)),
                    "mode": "t2va",
                    "prompt": (
                        f"detailed_description:\n[Shot 1] 50mm dolly push-in with small amplitude at slow speed. "
                        f"{beat_desc}"
                    ),
                }
            )

    return {
        "project": title,
        "target_duration_sec": sum(s["duration_sec"] for s in shots),
        "min_gameplay_ratio": 0.5,
        "defaults": {
            "aspect_ratio": "16:9",
            "fps": 24,
            "output_size": "1280x720",
        },
        "assets": {},
        "shots": shots,
    }


def infer_emotion(shot: dict[str, Any]) -> tuple[str, int]:
    explicit = shot.get("emotion")
    if isinstance(explicit, dict) and explicit.get("primary") in EMOTION_COLORS:
        intensity = int(explicit.get("intensity", 2))
        return str(explicit["primary"]), max(1, min(3, intensity))

    text = " ".join(
        [
            str(shot.get("title", "")),
            str(shot.get("prompt", "")),
            json.dumps(shot.get("hud") or {}),
        ]
    ).lower()

    if any(k in text for k in ("breach", "gunfire", "muzzle", "explosion", "chaos", "raid", "combat", "vault")):
        return "Chaos", 3
    if any(k in text for k in ("dread", "burner", "threat", "syndicate", "foreclosure", "shadow", "warning", "alert")):
        return "Dread", 2
    if any(k in text for k in ("tension", "standoff", "locked", "surveillance", "stalk", "ambush")):
        return "Tension", 2
    if any(k in text for k in ("coffee", "porch", "smile", "warm", "hand", "gift", "mug", "cardigan", "intimacy")):
        return "Intimacy", 2
    if any(k in text for k in ("triumph", "victory", "harvest", "celebrat", "payoff", "golden", "estate")):
        return "Triumph", 2
    if any(k in text for k in ("wonder", "valley", "vista", "mist", "sunrise", "reveal", "panoramic")):
        return "Wonder", 2
    if any(k in text for k in ("rain", "lonely", "shabby", "grief", "melancholy", "bandage", "abandoned")):
        return "Melancholy", 2
    if shot.get("category") == "title_card":
        return "Wonder", 1
    return "Serenity", 2


def infer_optics(shot: dict[str, Any]) -> dict[str, str]:
    explicit = shot.get("optics")
    if isinstance(explicit, dict):
        return {
            "camera": str(explicit.get("camera", "Cinema Digital")),
            "lens": str(explicit.get("lens", "50mm")),
            "aperture": str(explicit.get("aperture", "f/2.2")),
            "move": str(explicit.get("move", "Motivated Move")),
            "tempo": str(explicit.get("tempo", "Measured")),
        }

    cat = shot.get("category", "cinematic")
    prompt = str(shot.get("prompt", "")).lower()

    if cat == "title_card":
        return {
            "camera": "Motion Slate",
            "lens": "Vector",
            "aperture": "Flat",
            "move": "Static / Fade",
            "tempo": "Punctuation",
        }

    if cat == "gameplay":
        camera = "Isometric Engine"
        lens = "65mm Iso"
        aperture = "f/8"
        if "breach" in prompt or "combat" in prompt or "fast speed" in prompt:
            move = "Iso Tactical Track"
            tempo = "Kinetic Peak"
        elif "cutaway" in prompt:
            move = "Breach Cutaway"
            tempo = "Escalating"
        else:
            move = "Iso Calm Follow"
            tempo = "Slow Burn"
        return {"camera": camera, "lens": lens, "aperture": aperture, "move": move, "tempo": tempo}

    # Cinematic inference
    camera = "35mm Film" if ("35mm" in prompt or "anamorphic" in prompt or "prestige" in prompt) else "Cinema Digital"
    lens_match = re.search(r"\b(18|24|28|35|50|65|85|105|135)mm\b", prompt)
    lens = f"{lens_match.group(1)}mm" if lens_match else "50mm"
    aperture_map = {"18mm": "f/5.6", "24mm": "f/4", "28mm": "f/4", "35mm": "f/2.2", "50mm": "f/1.8", "85mm": "f/1.4", "135mm": "f/2.0"}
    aperture = aperture_map.get(lens, "f/2.0")

    if "dolly push-in" in prompt:
        move = "Dolly Push-In"
    elif "dolly pull-out" in prompt:
        move = "Dolly Pull-Out"
    elif "pedestal up" in prompt:
        move = "Pedestal Up"
    elif "over-the-shoulder" in prompt:
        move = "OTS Push-In"
    elif "handheld" in prompt:
        move = "Handheld"
    elif "arc " in prompt:
        move = "45° Arc"
    elif "static" in prompt or "locked tripod" in prompt:
        move = "Locked Tripod"
    else:
        move = "Tracking"

    tempo = "Kinetic Peak" if "fast speed" in prompt else ("Slow Burn" if int(shot.get("duration_sec", 8)) >= 10 else "Measured")
    return {"camera": camera, "lens": lens, "aperture": aperture, "move": move, "tempo": tempo}


def extract_beat_preview(prompt: str) -> tuple[str, list[str]]:
    """Return a clean action summary and list of dialogue lines from a structured prompt."""
    dialogues = [re.sub(r"\s+", " ", m.strip()) for m in DIALOGUE_RE.findall(prompt) if m.strip()]

    body = prompt
    for marker in ("integrated_multimodal_description:", "detailed_description:"):
        if marker in body:
            body = body.split(marker, 1)[1]
            break
    for stop in ("overall_soundscape:", "non_diegetic_music:"):
        if stop in body:
            body = body.split(stop, 1)[0]

    # Strip dialogue tags from body for cleaner action summary
    cleaned = DIALOGUE_RE.sub("", body)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > 280:
        cleaned = cleaned[:277].rstrip() + "..."
    return cleaned, dialogues


def render_emotion_wheel_svg(primary: str, intensity: int) -> str:
    """Render a compact 8-spoke radial Emotion Wheel SVG micro-badge."""
    import math

    cx, cy = 18, 18
    r_outer = 14.5
    r_inner = 4.5
    parts = [
        '<svg class="ew-svg" viewBox="0 0 36 36" width="32" height="32" aria-hidden="true">',
        '<circle cx="18" cy="18" r="16" fill="#0B0E12" stroke="rgba(255,255,255,0.12)" stroke-width="1"/>',
    ]
    for idx, (name, color) in enumerate(EMOTION_WHEEL):
        angle = math.radians(-90 + idx * 45)
        is_active = name == primary
        r_tip = r_outer if is_active else (r_inner + 4.5 + (1.5 if idx % 2 == 0 else 0))
        x1 = cx + r_inner * math.cos(angle)
        y1 = cy + r_inner * math.sin(angle)
        x2 = cx + r_tip * math.cos(angle)
        y2 = cy + r_tip * math.sin(angle)
        stroke = color if is_active else "rgba(255,255,255,0.18)"
        sw = "2.6" if is_active else "1.2"
        parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{stroke}" stroke-width="{sw}" stroke-linecap="round"/>'
        )
        if is_active:
            parts.append(f'<circle cx="{x2:.1f}" cy="{y2:.1f}" r="2.3" fill="{color}"/>')

    active_color = EMOTION_COLORS.get(primary, "#81B29A")
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="{1.6 + intensity * 0.7:.1f}" fill="{active_color}"/>')
    parts.append("</svg>")
    return "".join(parts)


def format_mmss(seconds: int) -> str:
    m, s = divmod(max(0, seconds), 60)
    return f"{m:d}:{s:02d}"


def build_storyboard_html(
    data: dict[str, Any],
    manifest_dir: Path,
    output_path: Path,
    embed_images: bool = False,
    columns: int = 3,
    title_override: str | None = None,
) -> str:
    project_title = title_override or str(data.get("project", "Untitled Production"))
    defaults = data.get("defaults") or {}
    assets: dict[str, str] = data.get("assets") or {}
    shots: list[dict[str, Any]] = data.get("shots") or []
    min_gp_ratio = float(data.get("min_gameplay_ratio", 0.0))

    total_sec = sum(int(s.get("duration_sec", 0)) for s in shots)
    gp_sec = sum(int(s.get("duration_sec", 0)) for s in shots if s.get("category") == "gameplay")
    cin_sec = sum(int(s.get("duration_sec", 0)) for s in shots if s.get("category") == "cinematic")
    tc_sec = sum(int(s.get("duration_sec", 0)) for s in shots if s.get("category") == "title_card")

    gp_pct = (gp_sec / total_sec * 100.0) if total_sec else 0.0
    cin_pct = (cin_sec / total_sec * 100.0) if total_sec else 0.0
    tc_pct = (tc_sec / total_sec * 100.0) if total_sec else 0.0

    acts: dict[int, dict[str, int]] = {}
    for s in shots:
        act_num = int(s.get("act", 1))
        acts.setdefault(act_num, {"count": 0, "sec": 0})
        acts[act_num]["count"] += 1
        acts[act_num]["sec"] += int(s.get("duration_sec", 0))

    act_buttons_html = "\n".join(
        f'<button class="filter-btn" data-filter="act-{act}">Act {act} '
        f'<span class="pill-count">{info["count"]} · {format_mmss(info["sec"])}</span></button>'
        for act, info in sorted(acts.items())
    )

    cards_html: list[str] = []
    for shot in shots:
        sid = str(shot.get("id", "s00"))
        act = int(shot.get("act", 1))
        title = str(shot.get("title", sid))
        cat = str(shot.get("category", "cinematic"))
        mode = str(shot.get("mode", "local"))
        dur = int(shot.get("duration_sec", 0))

        emotion_name, emotion_intensity = infer_emotion(shot)
        emotion_hex = EMOTION_COLORS.get(emotion_name, "#81B29A")
        optics = infer_optics(shot)

        # Thumbnail resolution
        thumb_ref = shot.get("first_frame") or ((shot.get("reference_images") or [None])[0])
        thumb_path = resolve_asset_path(manifest_dir, assets, thumb_ref) if thumb_ref else None
        thumb_src = image_src_for_html(thumb_path, output_path.parent, embed=embed_images)

        if cat == "title_card":
            tc = shot.get("title_card") or {}
            bg_hex = str(tc.get("bg_color", "0x0B1012")).replace("0x", "#")
            kicker = html.escape(str(tc.get("kicker", "")))
            headline = html.escape(str(tc.get("headline", title)))
            subtitle = html.escape(str(tc.get("subtitle", "")))
            media_html = (
                f'<div class="slate-frame" style="background:{html.escape(bg_hex)};">'
                f'<div class="slate-kicker">{kicker}</div>'
                f'<div class="slate-headline">{headline}</div>'
                f'<div class="slate-subtitle">{subtitle}</div>'
                f"</div>"
            )
            beat_text = f"Title slate ({dur}s): {tc.get('headline', title)}"
            dialogues: list[str] = []
        elif thumb_src:
            media_html = f'<img src="{html.escape(thumb_src)}" alt="{html.escape(title)}" loading="lazy"/>'
            beat_text, dialogues = extract_beat_preview(str(shot.get("prompt", "")))
        else:
            media_html = (
                '<div class="placeholder-frame">'
                '<div class="ph-icon">NO PLATE</div>'
                f'<div class="ph-title">{html.escape(title)}</div>'
                "</div>"
            )
            beat_text, dialogues = extract_beat_preview(str(shot.get("prompt", "")))

        # Asset chips
        ref_chips: list[str] = []
        if shot.get("first_frame"):
            ref_chips.append(f'<span class="chip chip-ref">1st: {html.escape(str(shot["first_frame"]))}</span>')
        for r in shot.get("reference_images") or []:
            ref_chips.append(f'<span class="chip chip-ref">Ref: {html.escape(str(r))}</span>')
        if shot.get("chain_from"):
            ref_chips.append(f'<span class="chip chip-chain">Chain &larr; {html.escape(str(shot["chain_from"]))}</span>')

        hud = shot.get("hud")
        if isinstance(hud, dict) and hud:
            hud_label = hud.get("location") or hud.get("day_time") or "HUD Active"
            ref_chips.append(f'<span class="chip chip-hud">HUD: {html.escape(str(hud_label))}</span>')

        chips_html = "".join(ref_chips) if ref_chips else '<span class="chip chip-muted">No external plates</span>'

        dialogue_html = ""
        if dialogues:
            q_items = "".join(f'<div class="dlg-line">&ldquo;{html.escape(d)}&rdquo;</div>' for d in dialogues[:2])
            dialogue_html = f'<div class="dlg-box">{q_items}</div>'

        intensity_dots = "".join(
            f'<span class="int-dot{" active" if i <= emotion_intensity else ""}" '
            f'style="{"background:" + emotion_hex if i <= emotion_intensity else ""}"></span>'
            for i in range(1, 4)
        )

        cat_class = f"cat-{cat}"
        cards_html.append(
            f"""
        <article class="shot-card {cat_class}" data-category="{html.escape(cat)}" data-act="act-{act}">
          <div class="card-media">
            {media_html}
            <div class="media-badge-tl"><span class="shot-id">{html.escape(sid.upper())}</span> &middot; {dur}s</div>
            <div class="media-badge-tr {cat_class}">{html.escape(cat.replace('_', ' ').upper())} &middot; {html.escape(mode)}</div>
            <div class="media-badge-bl">ACT {act}</div>
          </div>
          <div class="card-body">
            <div class="card-head">
              <h3 class="shot-title">{html.escape(title)}</h3>
              <div class="emotion-pill" title="Emotion Wheel: {html.escape(emotion_name)} (Intensity {emotion_intensity}/3)">
                {render_emotion_wheel_svg(emotion_name, emotion_intensity)}
                <div class="ew-meta">
                  <span class="ew-name" style="color:{emotion_hex}">{html.escape(emotion_name)}</span>
                  <span class="ew-int">{intensity_dots}</span>
                </div>
              </div>
            </div>
            <div class="optics-strip">
              <span class="opt-item"><strong>CAM</strong> {html.escape(optics["camera"])}</span>
              <span class="opt-item"><strong>LENS</strong> {html.escape(optics["lens"])}</span>
              <span class="opt-item"><strong>STOP</strong> {html.escape(optics["aperture"])}</span>
              <span class="opt-item"><strong>MOVE</strong> {html.escape(optics["move"])}</span>
              <span class="opt-item"><strong>TEMPO</strong> {html.escape(optics["tempo"])}</span>
            </div>
            <p class="beat-preview">{html.escape(beat_text or "No description provided.")}</p>
            {dialogue_html}
            <div class="chips-row">{chips_html}</div>
          </div>
        </article>"""
        )

    target_marker_html = ""
    if min_gp_ratio > 0:
        target_marker_html = (
            f'<div class="ratio-target" style="left:{min_gp_ratio * 100:.1f}%" '
            f'title="Target Min Gameplay Ratio: {min_gp_ratio * 100:.0f}%"></div>'
        )

    res_label = html.escape(str(defaults.get("output_size", "1280x720")))
    fps_label = html.escape(str(defaults.get("fps", 24)))
    aspect_label = html.escape(str(defaults.get("aspect_ratio", "16:9")))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{html.escape(project_title)} — Storyboard Studio</title>
<style>
  :root {{
    --bg: #0B0E12;
    --surface: #131820;
    --surface-2: #1A212C;
    --border: rgba(255,255,255,0.09);
    --text: #EEF2F6;
    --muted: #93A1B3;
    --accent-gp: #81B29A;
    --accent-cin: #E9C46A;
    --accent-tc: #6B8CAE;
    --cols: {max(2, min(4, columns))};
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif;
    line-height: 1.45;
  }}
  .page-wrap {{
    max-width: 1520px;
    margin: 0 auto;
    padding: 24px 28px 48px;
  }}
  .studio-header {{
    background: linear-gradient(135deg, #141B24 0%, #0F141B 100%);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 22px 26px;
    margin-bottom: 18px;
  }}
  .header-top {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: flex-start;
    gap: 16px;
  }}
  .eyebrow {{
    font-size: 11px;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--accent-cin);
    font-weight: 700;
    margin-bottom: 4px;
  }}
  h1 {{
    margin: 0;
    font-size: 24px;
    font-weight: 700;
    letter-spacing: -0.02em;
  }}
  .tech-meta {{
    margin-top: 6px;
    font-size: 12px;
    color: var(--muted);
  }}
  .kpi-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
  }}
  .kpi-box {{
    background: rgba(255,255,255,0.04);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 8px 14px;
    min-width: 96px;
  }}
  .kpi-val {{
    font-size: 18px;
    font-weight: 700;
    color: var(--text);
  }}
  .kpi-lbl {{
    font-size: 11px;
    color: var(--muted);
    text-transform: uppercase;
    letter-spacing: 0.06em;
  }}
  .ratio-section {{
    margin-top: 16px;
    padding-top: 14px;
    border-top: 1px solid var(--border);
  }}
  .ratio-labels {{
    display: flex;
    justify-content: space-between;
    font-size: 12px;
    color: var(--muted);
    margin-bottom: 6px;
  }}
  .ratio-bar {{
    position: relative;
    height: 10px;
    background: #1E2633;
    border-radius: 999px;
    overflow: hidden;
    display: flex;
  }}
  .seg-gp {{ background: var(--accent-gp); height: 100%; }}
  .seg-cin {{ background: var(--accent-cin); height: 100%; }}
  .seg-tc {{ background: var(--accent-tc); height: 100%; }}
  .ratio-target {{
    position: absolute;
    top: -2px;
    bottom: -2px;
    width: 2px;
    background: #FFFFFF;
    box-shadow: 0 0 6px rgba(255,255,255,0.8);
  }}
  .toolbar {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    margin-bottom: 18px;
  }}
  .filter-group {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }}
  .filter-btn {{
    background: var(--surface);
    color: var(--muted);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 7px 12px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.15s ease;
  }}
  .filter-btn:hover {{
    color: var(--text);
    border-color: rgba(255,255,255,0.22);
  }}
  .filter-btn.active {{
    background: #232D3B;
    color: #FFFFFF;
    border-color: var(--accent-cin);
  }}
  .pill-count {{
    opacity: 0.75;
    font-weight: 500;
    margin-left: 4px;
  }}
  .print-btn {{
    background: var(--accent-cin);
    color: #11151B;
    border: none;
    border-radius: 8px;
    padding: 8px 15px;
    font-size: 12px;
    font-weight: 700;
    cursor: pointer;
  }}
  .print-btn:hover {{ filter: brightness(1.08); }}
  .board-grid {{
    display: grid;
    grid-template-columns: repeat(var(--cols), minmax(0, 1fr));
    gap: 18px;
  }}
  @media (max-width: 1180px) {{
    .board-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  }}
  @media (max-width: 740px) {{
    .board-grid {{ grid-template-columns: 1fr; }}
  }}
  .shot-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow: hidden;
    display: flex;
    flex-direction: column;
    break-inside: avoid;
  }}
  .shot-card.hidden {{ display: none; }}
  .card-media {{
    position: relative;
    aspect-ratio: 16 / 9;
    background: #090C10;
    overflow: hidden;
    border-bottom: 1px solid var(--border);
  }}
  .card-media img {{
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }}
  .slate-frame {{
    width: 100%;
    height: 100%;
    display: flex;
    flex-direction: column;
    justify-content: center;
    align-items: center;
    text-align: center;
    padding: 18px;
  }}
  .slate-kicker {{ font-size: 10px; letter-spacing: 0.14em; color: #9CB3A6; margin-bottom: 6px; }}
  .slate-headline {{ font-size: 20px; font-weight: 800; color: #F3EFE4; letter-spacing: 0.04em; }}
  .slate-subtitle {{ font-size: 11px; color: #D8A866; margin-top: 6px; }}
  .placeholder-frame {{
    width: 100%;
    height: 100%;
    display: flex;
    flex-direction: column;
    justify-content: center;
    align-items: center;
    background: radial-gradient(circle at 50% 40%, #19212C 0%, #0D1117 100%);
    color: var(--muted);
    padding: 16px;
    text-align: center;
  }}
  .ph-icon {{
    font-size: 10px;
    letter-spacing: 0.16em;
    padding: 3px 8px;
    border: 1px dashed rgba(255,255,255,0.2);
    border-radius: 4px;
    margin-bottom: 8px;
  }}
  .ph-title {{ font-size: 13px; font-weight: 600; color: #C5D0DC; }}
  .media-badge-tl, .media-badge-tr, .media-badge-bl {{
    position: absolute;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.05em;
    padding: 3px 8px;
    border-radius: 6px;
    background: rgba(11,14,18,0.82);
    backdrop-filter: blur(4px);
    border: 1px solid rgba(255,255,255,0.12);
  }}
  .media-badge-tl {{ top: 8px; left: 8px; color: #FFFFFF; }}
  .media-badge-tr {{ top: 8px; right: 8px; text-transform: uppercase; }}
  .media-badge-tr.cat-gameplay {{ color: var(--accent-gp); }}
  .media-badge-tr.cat-cinematic {{ color: var(--accent-cin); }}
  .media-badge-tr.cat-title_card {{ color: var(--accent-tc); }}
  .media-badge-bl {{ bottom: 8px; left: 8px; color: var(--muted); }}
  .card-body {{
    padding: 13px 15px 14px;
    display: flex;
    flex-direction: column;
    gap: 10px;
    flex: 1;
  }}
  .card-head {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 10px;
  }}
  .shot-title {{
    margin: 0;
    font-size: 14px;
    font-weight: 700;
    color: var(--text);
    line-height: 1.3;
  }}
  .emotion-pill {{
    display: flex;
    align-items: center;
    gap: 6px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 2px 9px 2px 3px;
    flex-shrink: 0;
  }}
  .ew-meta {{ display: flex; flex-direction: column; line-height: 1.1; }}
  .ew-name {{ font-size: 10px; font-weight: 700; letter-spacing: 0.03em; }}
  .ew-int {{ display: flex; gap: 3px; margin-top: 2px; }}
  .int-dot {{ width: 5px; height: 5px; border-radius: 50%; background: rgba(255,255,255,0.14); }}
  .optics-strip {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px 10px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 6px 9px;
    font-size: 11px;
    color: #CBD5E1;
  }}
  .opt-item strong {{
    color: var(--muted);
    font-size: 9px;
    letter-spacing: 0.08em;
    margin-right: 3px;
  }}
  .beat-preview {{
    margin: 0;
    font-size: 12px;
    color: #C2CCD8;
    line-height: 1.48;
  }}
  .dlg-box {{
    border-left: 2px solid var(--accent-cin);
    background: rgba(233,196,106,0.07);
    padding: 6px 10px;
    border-radius: 0 6px 6px 0;
    font-size: 11.5px;
    color: #F4E7C3;
    font-style: italic;
  }}
  .chips-row {{
    margin-top: auto;
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
  }}
  .chip {{
    font-size: 10px;
    padding: 2px 7px;
    border-radius: 5px;
    background: rgba(255,255,255,0.05);
    border: 1px solid var(--border);
    color: var(--muted);
  }}
  .chip-hud {{ color: #81B29A; border-color: rgba(129,178,154,0.3); }}
  .chip-chain {{ color: #E9C46A; border-color: rgba(233,196,106,0.3); }}
  @media print {{
    body {{ background: #FFFFFF; color: #111827; }}
    .toolbar {{ display: none !important; }}
    .page-wrap {{ padding: 0; max-width: none; }}
    .studio-header {{ background: #F8FAFC; border-color: #CBD5E1; color: #111827; }}
    .kpi-box {{ background: #FFFFFF; border-color: #CBD5E1; }}
    .kpi-val {{ color: #111827; }}
    .shot-card {{ background: #FFFFFF; border-color: #CBD5E1; }}
    .shot-title {{ color: #111827; }}
    .optics-strip, .emotion-pill {{ background: #F1F5F9; border-color: #CBD5E1; color: #1E293B; }}
    .beat-preview {{ color: #334155; }}
    .board-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)) !important; gap: 12px; }}
  }}
</style>
</head>
<body>
  <div class="page-wrap">
    <header class="studio-header">
      <div class="header-top">
        <div>
          <div class="eyebrow">Storyboard Studio &middot; Pre-Visualization Beat Board</div>
          <h1>{html.escape(project_title)}</h1>
          <div class="tech-meta">Format: {aspect_label} &middot; {res_label} @ {fps_label}fps &middot; Emotion Wheel + Virtual Optics</div>
        </div>
        <div class="kpi-row">
          <div class="kpi-box"><div class="kpi-val">{format_mmss(total_sec)}</div><div class="kpi-lbl">Runtime ({total_sec}s)</div></div>
          <div class="kpi-box"><div class="kpi-val">{len(shots)}</div><div class="kpi-lbl">Shots</div></div>
          <div class="kpi-box"><div class="kpi-val">{gp_pct:.1f}%</div><div class="kpi-lbl">Gameplay</div></div>
          <div class="kpi-box"><div class="kpi-val">{cin_pct:.1f}%</div><div class="kpi-lbl">Cinematic</div></div>
        </div>
      </div>
      <div class="ratio-section">
        <div class="ratio-labels">
          <span>Gameplay {format_mmss(gp_sec)} ({gp_pct:.1f}%) &middot; Cinematic {format_mmss(cin_sec)} ({cin_pct:.1f}%) &middot; Title {format_mmss(tc_sec)} ({tc_pct:.1f}%)</span>
          <span>{"Target Min Gameplay: " + f"{min_gp_ratio * 100:.0f}%" if min_gp_ratio > 0 else ""}</span>
        </div>
        <div class="ratio-bar">
          <div class="seg-gp" style="width:{gp_pct:.2f}%"></div>
          <div class="seg-cin" style="width:{cin_pct:.2f}%"></div>
          <div class="seg-tc" style="width:{tc_pct:.2f}%"></div>
          {target_marker_html}
        </div>
      </div>
    </header>

    <div class="toolbar">
      <div class="filter-group" id="filterGroup">
        <button class="filter-btn active" data-filter="all">All <span class="pill-count">{len(shots)}</span></button>
        <button class="filter-btn" data-filter="gameplay">Gameplay</button>
        <button class="filter-btn" data-filter="cinematic">Cinematic</button>
        <button class="filter-btn" data-filter="title_card">Title Cards</button>
        {act_buttons_html}
      </div>
      <button class="print-btn" onclick="window.print()">Print / Save PDF</button>
    </div>

    <main class="board-grid" id="boardGrid">
      {"".join(cards_html)}
    </main>
  </div>

<script>
(function() {{
  const btns = document.querySelectorAll('.filter-btn');
  const cards = document.querySelectorAll('.shot-card');
  btns.forEach(btn => {{
    btn.addEventListener('click', () => {{
      btns.forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      const f = btn.dataset.filter;
      cards.forEach(c => {{
        if (f === 'all' || c.dataset.category === f || c.dataset.act === f) {{
          c.classList.remove('hidden');
        }} else {{
          c.classList.add('hidden');
        }}
      }});
    }});
  }});
}})();
</script>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build a printable Storyboard Studio HTML board from manifest.json or a plain-text script."
    )
    parser.add_argument("--manifest", help="Path to existing manifest.json")
    parser.add_argument("--init-script", help="Path to plain-text script/beat list to scaffold a manifest")
    parser.add_argument("--out-manifest", help="Where to write the scaffolded manifest.json (with --init-script)")
    parser.add_argument("--output", required=True, help="Output HTML storyboard path")
    parser.add_argument("--embed-images", action="store_true", help="Embed plate images as base64 data URIs")
    parser.add_argument("--columns", type=int, default=3, choices=[2, 3, 4], help="Desktop grid columns (default: 3)")
    parser.add_argument("--title", help="Optional project title override")
    args = parser.parse_args()

    if not args.manifest and not args.init_script:
        parser.error("Provide either --manifest or --init-script.")

    if args.init_script:
        script_path = Path(args.init_script).resolve()
        data = parse_script_to_manifest(script_path, project_title=args.title)
        manifest_dir = script_path.parent
        if args.out_manifest:
            out_m = Path(args.out_manifest).resolve()
            out_m.parent.mkdir(parents=True, exist_ok=True)
            out_m.write_text(json.dumps(data, indent=2), encoding="utf-8")
            manifest_dir = out_m.parent
            print(f"Wrote scaffolded manifest: {out_m}")
    else:
        manifest_path = Path(args.manifest).resolve()
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_dir = manifest_path.parent

    output_path = Path(args.output).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    html_doc = build_storyboard_html(
        data=data,
        manifest_dir=manifest_dir,
        output_path=output_path,
        embed_images=args.embed_images,
        columns=args.columns,
        title_override=args.title,
    )
    output_path.write_text(html_doc, encoding="utf-8")
    print(f"Wrote Storyboard Studio HTML: {output_path} ({len(data.get('shots', []))} shots)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
