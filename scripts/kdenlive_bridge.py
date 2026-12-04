#!/usr/bin/env python3
"""Convert an open-cinema-skills manifest.json directly into a Kdenlive (.kdenlive / MLT XML) project.

Stdlib-only Python 3.11+ (xml.etree.ElementTree) + optional ffprobe for audio stream probing.
"""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from typing import Any

# Kdenlive guide type indices (category colors)
KDENLIVE_GUIDE_TYPES = {
    "cinematic": 1,   # Blue
    "gameplay": 2,    # Green
    "title_card": 3,  # Yellow / Orange
}

DIALOGUE_RE = re.compile(r"<d>(?:\[[^\]]+\]\s*)?(.*?)</d>", re.DOTALL)


def fps_to_num_den(fps: float) -> tuple[int, int]:
    rounded = round(fps, 3)
    if abs(rounded - 23.976) < 0.005:
        return 24000, 1001
    if abs(rounded - 29.97) < 0.005:
        return 30000, 1001
    if abs(rounded - 59.94) < 0.005:
        return 60000, 1001
    if abs(fps - round(fps)) < 1e-6:
        return int(round(fps)), 1
    frac = Fraction(str(fps)).limit_denominator(1001)
    return frac.numerator, frac.denominator


def frames_to_mlt_clock(frames: int, fps: float) -> str:
    """Format a frame count as MLT HH:MM:SS.mmm clock string."""
    total_ms = max(0, round((frames / fps) * 1000.0))
    ms = total_ms % 1000
    total_sec = total_ms // 1000
    ss = total_sec % 60
    mm = (total_sec // 60) % 60
    hh = total_sec // 3600
    return f"{hh:02d}:{mm:02d}:{ss:02d}.{ms:03d}"


def parse_output_size(defaults: dict[str, Any], width_override: int | None, height_override: int | None) -> tuple[int, int]:
    if width_override and height_override:
        return width_override, height_override
    raw = str(defaults.get("output_size", "1280x720"))
    try:
        w_str, h_str = raw.lower().split("x", 1)
        w, h = int(w_str), int(h_str)
        if w > 0 and h > 0:
            return width_override or w, height_override or h
    except ValueError:
        pass
    return width_override or 1280, height_override or 720


def probe_has_audio(media_path: Path, default_audio: bool) -> bool:
    if not media_path.exists():
        return default_audio
    if not shutil.which("ffprobe"):
        return default_audio
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "json",
            str(media_path),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return default_audio
    try:
        info = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return default_audio
    return any(s.get("codec_type") == "audio" for s in info.get("streams", []))


def format_media_path(media_path: Path, output_dir: Path, absolute_paths: bool) -> str:
    resolved = media_path.resolve()
    if absolute_paths:
        return resolved.as_posix()
    try:
        rel = os.path.relpath(resolved, output_dir.resolve())
        return rel.replace("\\", "/")
    except ValueError:
        return resolved.as_posix()


def resolve_shot_media(shot_id: str, staged_dir: Path, clips_dir: Path) -> tuple[Path, bool]:
    staged = staged_dir / f"{shot_id}.mp4"
    if staged.exists():
        return staged, True
    clip = clips_dir / f"{shot_id}.mp4"
    if clip.exists():
        return clip, True
    return clip, False


def add_prop(parent: ET.Element, name: str, value: Any) -> ET.Element:
    prop = ET.SubElement(parent, "property", {"name": name})
    prop.text = str(value)
    return prop


def build_kdenlive_title_xml(
    kicker: str,
    headline: str,
    subtitle: str,
    width: int,
    height: int,
    bg_hex: str = "#0B1012",
) -> str:
    """Build Kdenlive kdenlivetitle XML payload for native editable title cards."""
    bg_clean = bg_hex.replace("0x", "#")
    if not bg_clean.startswith("#"):
        bg_clean = f"#{bg_clean}"
    if len(bg_clean) == 7:
        bg_color_attr = f"#ff{bg_clean.lstrip('#').lower()}"
    else:
        bg_color_attr = "#ff0b1012"

    cy = height // 2
    cx = width // 2
    kicker_esc = html.escape(kicker)
    head_esc = html.escape(headline)
    sub_esc = html.escape(subtitle)
    return (
        f'<kdenlivetitle duration="120" LC_NUMERIC="C" width="{width}" height="{height}" out="119">'
        f'<item type="QGraphicsRectItem" z-index="0">'
        f'<position x="0" y="0"><transform>1,0,0,0,1,0,0,0,1</transform></position>'
        f'<content brushcolor="{bg_color_attr}" pencolor="#00000000" penwidth="0" rect="0,0,{width},{height}"/>'
        f'</item>'
        f'<item type="QGraphicsTextItem" z-index="1">'
        f'<position x="{max(40, cx - 420)}" y="{max(40, cy - 110)}"><transform>1,0,0,0,1,0,0,0,1</transform></position>'
        f'<content font="DejaVu Sans" font-size="22" font-weight="600" font-color="#ff9fb3c8">{kicker_esc}</content>'
        f'</item>'
        f'<item type="QGraphicsTextItem" z-index="2">'
        f'<position x="{max(40, cx - 420)}" y="{max(80, cy - 40)}"><transform>1,0,0,0,1,0,0,0,1</transform></position>'
        f'<content font="DejaVu Sans" font-size="56" font-weight="700" font-color="#fff4f7fa">{head_esc}</content>'
        f'</item>'
        f'<item type="QGraphicsTextItem" z-index="3">'
        f'<position x="{max(40, cx - 420)}" y="{min(height - 60, cy + 50)}"><transform>1,0,0,0,1,0,0,0,1</transform></position>'
        f'<content font="DejaVu Sans" font-size="20" font-weight="400" font-color="#ffb8c7d4">{sub_esc}</content>'
        f'</item>'
        f'<startviewport rect="0,0,{width},{height}"/>'
        f'<endviewport rect="0,0,{width},{height}"/>'
        f'<background color="{bg_color_attr}"/>'
        f'</kdenlivetitle>'
    )


def build_subtitle_overlay_xml(text: str, width: int, height: int) -> str:
    esc = html.escape(text)
    y_pos = max(40, height - 110)
    x_pos = max(60, int(width * 0.08))
    return (
        f'<kdenlivetitle duration="120" LC_NUMERIC="C" width="{width}" height="{height}" out="119">'
        f'<item type="QGraphicsTextItem" z-index="1">'
        f'<position x="{x_pos}" y="{y_pos}"><transform>1,0,0,0,1,0,0,0,1</transform></position>'
        f'<content font="DejaVu Sans" font-size="26" font-weight="600" font-color="#ffffffff" '
        f'shadow="#cc000000" shadow-x="2" shadow-y="2">{esc}</content>'
        f'</item>'
        f'<startviewport rect="0,0,{width},{height}"/>'
        f'<endviewport rect="0,0,{width},{height}"/>'
        f'<background color="#00000000"/>'
        f'</kdenlivetitle>'
    )


def extract_shot_overlay_text(shot: dict[str, Any]) -> str:
    prompt = str(shot.get("prompt") or "")
    lines = [seg.strip() for seg in DIALOGUE_RE.findall(prompt) if seg.strip()]
    if lines:
        return " ".join(lines)
    hud = shot.get("hud")
    if isinstance(hud, dict):
        parts = [str(hud.get(k)) for k in ("location", "day_time", "objective") if hud.get(k)]
        if parts:
            return " | ".join(parts)
    return ""


def validate_kdenlive_xml(xml_text: str, expected_total_frames: int) -> dict[str, Any]:
    """Validate structural integrity and track frame alignment of the generated MLT XML."""
    root = ET.fromstring(xml_text)
    if root.tag != "mlt":
        raise ValueError(f"Root tag must be <mlt>, got <{root.tag}>")

    profile = root.find("profile")
    if profile is None:
        raise ValueError("Missing MLT <profile> element.")
    for attr in ("width", "height", "frame_rate_num", "frame_rate_den"):
        if int(profile.attrib.get(attr, 0)) <= 0:
            raise ValueError(f"Invalid <profile> attribute {attr}={profile.attrib.get(attr)!r}")

    defined_ids: set[str] = set()
    for elem in root:
        eid = elem.attrib.get("id")
        if eid:
            defined_ids.add(eid)

    # Check every entry/track producer reference resolves
    for entry in root.findall(".//entry"):
        pid = entry.attrib.get("producer")
        if pid not in defined_ids:
            raise ValueError(f"Playlist <entry> references unknown producer '{pid}'")
    for trk in root.findall(".//track"):
        pid = trk.attrib.get("producer")
        if pid not in defined_ids:
            raise ValueError(f"Tractor <track> references unknown producer '{pid}'")

    # Verify V1, A1, S1 playlist frame sums match expected_total_frames
    track_frames: dict[str, int] = {}
    for pl_id, label in (("playlist_v1", "V1"), ("playlist_a1", "A1"), ("playlist_s1", "S1")):
        pl = root.find(f"./playlist[@id='{pl_id}']")
        if pl is None:
            raise ValueError(f"Missing required playlist '{pl_id}' ({label})")
        total = 0
        for child in pl:
            if child.tag == "entry":
                in_f = int(child.attrib["in"])
                out_f = int(child.attrib["out"])
                total += (out_f - in_f) + 1
            elif child.tag == "blank":
                total += int(child.attrib["length"])
        if total != expected_total_frames:
            raise ValueError(
                f"Track {label} ({pl_id}) duration {total} frames != expected {expected_total_frames} frames"
            )
        track_frames[label] = total

    return {
        "valid": True,
        "width": int(profile.attrib["width"]),
        "height": int(profile.attrib["height"]),
        "frame_rate_num": int(profile.attrib["frame_rate_num"]),
        "frame_rate_den": int(profile.attrib["frame_rate_den"]),
        "track_frames": track_frames,
    }


def build_kdenlive_project(
    manifest_path: Path,
    output_path: Path,
    clips_dir: Path | None = None,
    staged_dir: Path | None = None,
    absolute_paths: bool = False,
    strict_missing: bool = False,
    width_override: int | None = None,
    height_override: int | None = None,
) -> tuple[str, dict[str, Any]]:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_dir = manifest_path.resolve().parent
    defaults = data.get("defaults") or {}
    fps = float(defaults.get("fps", 24.0))
    fps_num, fps_den = fps_to_num_den(fps)
    width, height = parse_output_size(defaults, width_override, height_override)
    g = math.gcd(width, height)
    dar_num, dar_den = width // g, height // g

    resolved_clips_dir = (clips_dir or (manifest_dir / "renders" / "clips")).resolve()
    resolved_staged_dir = (staged_dir or (manifest_dir / "renders" / "staged")).resolve()
    output_dir = output_path.resolve().parent

    shots: list[dict[str, Any]] = data.get("shots") or []
    if not shots:
        raise ValueError(f"Manifest contains zero shots: {manifest_path}")

    project_name = str(data.get("project") or manifest_path.stem)
    root = ET.Element(
        "mlt",
        {
            "LC_NUMERIC": "C",
            "producer": "main_bin",
            "root": output_dir.as_posix(),
            "version": "7.22.0",
        },
    )

    ET.SubElement(
        root,
        "profile",
        {
            "description": f"OpenCinema {width}x{height} {fps:g}fps",
            "width": str(width),
            "height": str(height),
            "progressive": "1",
            "sample_aspect_num": "1",
            "sample_aspect_den": "1",
            "display_aspect_num": str(dar_num),
            "display_aspect_den": str(dar_den),
            "frame_rate_num": str(fps_num),
            "frame_rate_den": str(fps_den),
            "colorspace": "709",
        },
    )

    # Background black track producer
    black = ET.SubElement(root, "producer", {"id": "black_track", "in": "0", "out": "0"})
    add_prop(black, "mlt_service", "color")
    add_prop(black, "resource", "0")
    add_prop(black, "aspect_ratio", "1")
    add_prop(black, "mlt_image_format", "rgba")

    bin_entries: list[tuple[str, int]] = []
    v1_items: list[tuple[str, int]] = []
    a1_items: list[tuple[str | None, int]] = []
    s1_items: list[tuple[str | None, int]] = []
    guides: list[dict[str, Any]] = []

    missing_clips: list[str] = []
    found_clips = 0
    title_card_producers = 0
    overlay_producers = 0
    cursor_frames = 0
    prev_act: int | None = None
    prev_category: str | None = None

    for idx, shot in enumerate(shots, start=1):
        sid = str(shot["id"])
        act = int(shot.get("act", 0))
        title = str(shot.get("title", sid))
        category = str(shot.get("category", "cinematic"))
        mode = str(shot.get("mode", ""))
        dur_sec = float(shot.get("duration_sec", 0))
        dur_frames = max(1, int(round(dur_sec * fps)))
        out_frame = dur_frames - 1

        media_path, exists = resolve_shot_media(sid, resolved_staged_dir, resolved_clips_dir)
        if exists:
            found_clips += 1
        elif category != "title_card":
            missing_clips.append(sid)
            if strict_missing:
                continue

        prod_id = f"producer_{sid}"
        clip_label = f"{sid} — {title}"
        prod = ET.SubElement(root, "producer", {"id": prod_id, "in": "0", "out": str(out_frame)})
        add_prop(prod, "length", dur_frames)
        add_prop(prod, "eof", "pause")
        add_prop(prod, "kdenlive:id", idx + 1)
        add_prop(prod, "kdenlive:folderid", "-1")
        add_prop(prod, "open_cinema:shot_id", sid)
        add_prop(prod, "open_cinema:act", act)
        add_prop(prod, "open_cinema:category", category)
        add_prop(prod, "open_cinema:mode", mode)
        if shot.get("prompt"):
            add_prop(prod, "open_cinema:prompt", str(shot["prompt"]))

        if category == "title_card" and not exists:
            tc = shot.get("title_card") or {}
            title_xml = build_kdenlive_title_xml(
                kicker=str(tc.get("kicker", "")),
                headline=str(tc.get("headline", title)),
                subtitle=str(tc.get("subtitle", "")),
                width=width,
                height=height,
                bg_hex=str(tc.get("bg_color", "0x0B1012")),
            )
            add_prop(prod, "mlt_service", "kdenlivetitle")
            add_prop(prod, "kdenlive:clip_type", "2")
            add_prop(prod, "kdenlive:clipname", clip_label)
            add_prop(prod, "xmldata", title_xml)
            has_audio = False
            title_card_producers += 1
        else:
            res_str = format_media_path(media_path, output_dir, absolute_paths)
            add_prop(prod, "resource", res_str)
            add_prop(prod, "mlt_service", "avformat-novalidate")
            add_prop(prod, "kdenlive:clip_type", "0")
            add_prop(prod, "kdenlive:clipname", clip_label if exists else f"[OFFLINE] {clip_label}")
            has_audio = probe_has_audio(media_path, default_audio=(category != "title_card"))

        bin_entries.append((prod_id, out_frame))
        v1_items.append((prod_id, out_frame))
        a1_items.append((prod_id if has_audio else None, dur_frames))

        # S1 overlay / subtitle producer when dialogue or HUD metadata exists
        overlay_text = extract_shot_overlay_text(shot)
        if overlay_text:
            s_prod_id = f"subtitle_{sid}"
            s_prod = ET.SubElement(root, "producer", {"id": s_prod_id, "in": "0", "out": str(out_frame)})
            add_prop(s_prod, "length", dur_frames)
            add_prop(s_prod, "eof", "pause")
            add_prop(s_prod, "mlt_service", "kdenlivetitle")
            add_prop(s_prod, "kdenlive:id", 1000 + idx)
            add_prop(s_prod, "kdenlive:folderid", "-1")
            add_prop(s_prod, "kdenlive:clip_type", "2")
            add_prop(s_prod, "kdenlive:clipname", f"S1: {sid}")
            add_prop(s_prod, "xmldata", build_subtitle_overlay_xml(overlay_text, width, height))
            bin_entries.append((s_prod_id, out_frame))
            s1_items.append((s_prod_id, dur_frames))
            overlay_producers += 1
        else:
            s1_items.append((None, dur_frames))

        # Timeline guides for Act and gameplay/cinematic/title_card boundaries
        act_changed = prev_act != act
        cat_changed = prev_category != category
        if act_changed or cat_changed:
            if act_changed and cat_changed:
                comment = f"Act {act} — {category}: {sid}"
            elif act_changed:
                comment = f"Act {act}: {sid}"
            else:
                comment = f"{category}: {sid}"
            guides.append(
                {
                    "pos": cursor_frames,
                    "comment": comment,
                    "type": KDENLIVE_GUIDE_TYPES.get(category, 0),
                }
            )
        prev_act = act
        prev_category = category
        cursor_frames += dur_frames

    if strict_missing and missing_clips:
        raise FileNotFoundError(
            "Missing rendered clips (--strict): " + ", ".join(missing_clips)
        )

    # Update black_track length to match timeline
    black.attrib["out"] = str(max(0, cursor_frames - 1))
    add_prop(black, "length", max(1, cursor_frames))

    # Build V1, A1, S1 playlists & track tractors
    def make_track_playlist(pl_id: str, track_id: str, track_name: str, is_audio: bool, items: list[tuple[str | None, int]], is_entry_out: bool = False) -> None:
        pl = ET.SubElement(root, "playlist", {"id": pl_id})
        if is_audio:
            add_prop(pl, "kdenlive:audio_track", "1")
        for prod_id, val in items:
            if prod_id is None:
                ET.SubElement(pl, "blank", {"length": str(val)})
            else:
                out_f = val if is_entry_out else (val - 1)
                ET.SubElement(pl, "entry", {"producer": prod_id, "in": "0", "out": str(out_f)})

        trk = ET.SubElement(root, "tractor", {"id": track_id, "in": "0", "out": str(max(0, cursor_frames - 1))})
        add_prop(trk, "kdenlive:track_name", track_name)
        add_prop(trk, "kdenlive:audio_track", "1" if is_audio else "0")
        ET.SubElement(trk, "track", {"producer": pl_id})

    make_track_playlist("playlist_a1", "track_a1", "A1", True, a1_items, is_entry_out=False)
    make_track_playlist("playlist_v1", "track_v1", "V1", False, v1_items, is_entry_out=True)
    make_track_playlist("playlist_s1", "track_s1", "S1", False, s1_items, is_entry_out=False)

    # Main project bin with guides & docproperties
    main_bin = ET.SubElement(root, "playlist", {"id": "main_bin"})
    add_prop(main_bin, "kdenlive:docproperties.kdenliveversion", "24.08.0")
    add_prop(main_bin, "kdenlive:docproperties.decimalPoint", ".")
    add_prop(main_bin, "kdenlive:docproperties.documentid", "opencinema")
    add_prop(main_bin, "kdenlive:docproperties.projectname", project_name)
    add_prop(main_bin, "kdenlive:docproperties.position", "0")
    add_prop(main_bin, "kdenlive:docproperties.guides", json.dumps(guides, ensure_ascii=False))
    add_prop(main_bin, "open_cinema:manifest", manifest_path.resolve().as_posix())
    add_prop(main_bin, "xml_retain", "1")
    for prod_id, out_f in bin_entries:
        ET.SubElement(main_bin, "entry", {"producer": prod_id, "in": "0", "out": str(out_f)})

    # Main timeline tractor combining black_track, A1, V1, S1
    main_tractor = ET.SubElement(
        root,
        "tractor",
        {"id": "tractor_main", "in": "0", "out": str(max(0, cursor_frames - 1))},
    )
    add_prop(main_tractor, "kdenlive:projectTractor", "1")
    ET.SubElement(main_tractor, "track", {"producer": "black_track"})
    ET.SubElement(main_tractor, "track", {"producer": "track_a1", "hide": "video"})
    ET.SubElement(main_tractor, "track", {"producer": "track_v1", "hide": "audio"})
    ET.SubElement(main_tractor, "track", {"producer": "track_s1", "hide": "audio"})

    t_mix = ET.SubElement(main_tractor, "transition", {"id": "transition_a1_mix"})
    add_prop(t_mix, "a_track", "0")
    add_prop(t_mix, "b_track", "1")
    add_prop(t_mix, "mlt_service", "mix")
    add_prop(t_mix, "always_active", "1")
    add_prop(t_mix, "sum", "1")

    for idx_t, b_trk in ((1, "2"), (2, "3")):
        t_comp = ET.SubElement(main_tractor, "transition", {"id": f"transition_comp_{idx_t}"})
        add_prop(t_comp, "a_track", "0")
        add_prop(t_comp, "b_track", b_trk)
        add_prop(t_comp, "mlt_service", "qtblend")
        add_prop(t_comp, "always_active", "1")

    ET.indent(root, space="  ")
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    xml_text = xml_bytes.decode("utf-8") + "\n"

    validation = validate_kdenlive_xml(xml_text, expected_total_frames=cursor_frames)
    summary = {
        "project": project_name,
        "manifest": str(manifest_path.resolve()),
        "output": str(output_path.resolve()),
        "fps": fps,
        "fps_rational": f"{fps_num}/{fps_den}",
        "resolution": f"{width}x{height}",
        "total_frames": cursor_frames,
        "total_duration_sec": round(cursor_frames / fps, 3),
        "shots": len(shots),
        "found_media_clips": found_clips,
        "offline_clips": len(missing_clips),
        "title_card_producers": title_card_producers,
        "s1_overlay_producers": overlay_producers,
        "guides": len(guides),
        "tracks": ["V1", "A1", "S1"],
        "validation": validation,
    }
    return xml_text, summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Convert an open-cinema-skills manifest.json directly into a Kdenlive (.kdenlive) MLT XML project."
    )
    parser.add_argument("manifest_pos", nargs="?", type=Path, help="Optional positional path to manifest.json")
    parser.add_argument("--manifest", "-m", type=Path, default=None, help="Path to manifest.json")
    parser.add_argument("--output", "-o", type=Path, required=True, help="Output .kdenlive file path")
    parser.add_argument("--clips-dir", type=Path, default=None, help="Override raw clips directory")
    parser.add_argument("--staged-dir", type=Path, default=None, help="Override staged clips directory")
    parser.add_argument("--width", type=int, default=None, help="Override profile width")
    parser.add_argument("--height", type=int, default=None, help="Override profile height")
    parser.add_argument("--absolute-paths", action="store_true", help="Write absolute clip paths instead of relative paths")
    parser.add_argument("--strict", action="store_true", help="Fail if any non-title_card clip is missing on disk")
    parser.add_argument("--dry-run", action="store_true", help="Build and validate MLT XML without writing --output")
    args = parser.parse_args()

    manifest_path = args.manifest or args.manifest_pos
    if manifest_path is None:
        print("ERROR: Provide --manifest <path/to/manifest.json>", file=sys.stderr)
        return 2

    try:
        xml_text, summary = build_kdenlive_project(
            manifest_path=manifest_path,
            output_path=args.output,
            clips_dir=args.clips_dir,
            staged_dir=args.staged_dir,
            absolute_paths=args.absolute_paths,
            strict_missing=args.strict,
            width_override=args.width,
            height_override=args.height,
        )
    except (FileNotFoundError, ValueError, ET.ParseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if not args.dry_run:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(xml_text, encoding="utf-8")

    summary["dry_run"] = bool(args.dry_run)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
