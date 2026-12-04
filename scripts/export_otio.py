#!/usr/bin/env python3
"""Export an open-cinema-skills manifest.json to OpenTimelineIO (.otio),
Final Cut Pro X (.fcpxml v1.11), or Premiere Pro / FCP7 XML (.xml xmeml v5).

Stdlib-only Python 3.11+ + ffprobe (no external opentimelineio/otioconvert package required).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

CATEGORY_MARKER_COLORS = {
    "gameplay": "GREEN",
    "cinematic": "BLUE",
    "title_card": "ORANGE",
}


def rational_time(value: float, rate: float) -> dict:
    return {
        "OTIO_SCHEMA": "RationalTime.1",
        "rate": float(rate),
        "value": float(value),
    }


def time_range(start_frames: float, duration_frames: float, rate: float) -> dict:
    return {
        "OTIO_SCHEMA": "TimeRange.1",
        "start_time": rational_time(start_frames, rate),
        "duration": rational_time(duration_frames, rate),
    }


def make_marker(
    name: str,
    color: str,
    start_frames: float,
    rate: float,
    comment: str = "",
    metadata: dict | None = None,
) -> dict:
    return {
        "OTIO_SCHEMA": "Marker.2",
        "metadata": {"open_cinema": metadata} if metadata else {},
        "name": name,
        "marked_range": time_range(start_frames, 0.0, rate),
        "color": color,
        "comment": comment,
    }


def probe_media(media_path: Path, fallback_duration: float) -> tuple[float, bool]:
    """Return (available_duration_sec, has_audio) using ffprobe."""
    if not shutil.which("ffprobe"):
        return fallback_duration, True

    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,duration:format=duration",
            "-of",
            "json",
            str(media_path),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        return fallback_duration, False

    try:
        info = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return fallback_duration, False

    streams = info.get("streams", [])
    has_audio = any(s.get("codec_type") == "audio" for s in streams)

    dur = fallback_duration
    fmt_dur = (info.get("format") or {}).get("duration")
    if fmt_dur is not None:
        try:
            parsed = float(fmt_dur)
            if parsed > 0:
                dur = parsed
        except (TypeError, ValueError):
            pass
    return dur, has_audio


def format_target_url(media_path: Path, output_dir: Path, absolute_paths: bool) -> str:
    resolved = media_path.resolve()
    if absolute_paths:
        return resolved.as_uri()
    try:
        rel = os.path.relpath(resolved, output_dir.resolve())
        return rel.replace("\\", "/")
    except ValueError:
        # Cross-drive paths on Windows cannot be relative; fall back to file:// URI.
        return resolved.as_uri()


def resolve_shot_media(
    shot_id: str,
    staged_dir: Path,
    clips_dir: Path,
) -> Path | None:
    staged_candidate = staged_dir / f"{shot_id}.mp4"
    if staged_candidate.exists():
        return staged_candidate
    clip_candidate = clips_dir / f"{shot_id}.mp4"
    if clip_candidate.exists():
        return clip_candidate
    return None


def build_media_reference(
    shot_id: str,
    media_path: Path | None,
    output_dir: Path,
    absolute_paths: bool,
    available_duration_sec: float,
    fps: float,
) -> dict:
    avail_frames = round(available_duration_sec * fps, 6)
    avail_range = time_range(0.0, avail_frames, fps)
    if media_path is None:
        return {
            "OTIO_SCHEMA": "MissingReference.1",
            "metadata": {},
            "name": f"{shot_id}.mp4 (missing)",
            "available_range": avail_range,
            "available_image_bounds": None,
        }
    return {
        "OTIO_SCHEMA": "ExternalReference.1",
        "metadata": {},
        "name": media_path.name,
        "available_range": avail_range,
        "available_image_bounds": None,
        "target_url": format_target_url(media_path, output_dir, absolute_paths),
    }


def build_clip(
    name: str,
    duration_frames: float,
    fps: float,
    media_ref: dict,
    metadata: dict | None = None,
    markers: list[dict] | None = None,
) -> dict:
    return {
        "OTIO_SCHEMA": "Clip.2",
        "metadata": {"open_cinema": metadata} if metadata else {},
        "name": name,
        "source_range": time_range(0.0, duration_frames, fps),
        "effects": [],
        "markers": markers or [],
        "enabled": True,
        "media_references": {
            "DEFAULT_MEDIA": media_ref,
        },
        "active_media_reference_key": "DEFAULT_MEDIA",
    }


def build_gap(duration_frames: float, fps: float) -> dict:
    return {
        "OTIO_SCHEMA": "Gap.1",
        "metadata": {},
        "name": "gap",
        "source_range": time_range(0.0, duration_frames, fps),
        "effects": [],
        "markers": [],
        "enabled": True,
    }


def export_otio(
    manifest_path: Path,
    output_path: Path,
    clips_dir: Path | None = None,
    staged_dir: Path | None = None,
    absolute_paths: bool = False,
    no_missing_error: bool = False,
) -> dict:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_dir = manifest_path.resolve().parent
    defaults = data.get("defaults") or {}
    fps = float(defaults.get("fps", 24.0))

    resolved_clips_dir = (clips_dir or (manifest_dir / "renders" / "clips")).resolve()
    resolved_staged_dir = (staged_dir or (manifest_dir / "renders" / "staged")).resolve()
    output_dir = output_path.resolve().parent

    shots: list[dict] = data.get("shots", [])
    if not shots:
        raise ValueError(f"Manifest contains zero shots: {manifest_path}")

    missing_shots: list[str] = []
    v1_children: list[dict] = []
    a1_children: list[dict] = []

    prev_act: int | None = None
    prev_category: str | None = None

    for shot in shots:
        sid = str(shot["id"])
        act = int(shot.get("act", 0))
        title = str(shot.get("title", sid))
        category = str(shot.get("category", "cinematic"))
        mode = str(shot.get("mode", ""))
        duration_sec = float(shot.get("duration_sec", 0))
        duration_frames = round(duration_sec * fps, 6)

        media_path = resolve_shot_media(sid, resolved_staged_dir, resolved_clips_dir)
        if media_path is None:
            if not no_missing_error:
                missing_shots.append(sid)
                continue
            avail_dur = duration_sec
            has_audio = category != "title_card"
        else:
            avail_dur, has_audio = probe_media(media_path, duration_sec)

        clip_meta = {
            "shot_id": sid,
            "act": act,
            "title": title,
            "category": category,
            "mode": mode,
            "prompt": shot.get("prompt"),
            "first_frame": shot.get("first_frame"),
            "reference_images": shot.get("reference_images"),
            "hud": shot.get("hud"),
        }

        markers: list[dict] = []
        act_changed = prev_act != act
        cat_changed = prev_category != category
        if act_changed or cat_changed:
            color = CATEGORY_MARKER_COLORS.get(category, "WHITE")
            if act_changed and cat_changed:
                m_name = f"Act {act} — {category}"
            elif act_changed:
                m_name = f"Act {act}"
            else:
                m_name = category
            markers.append(
                make_marker(
                    name=m_name,
                    color=color,
                    start_frames=0.0,
                    rate=fps,
                    comment=f"{sid}: {title} ({mode})",
                    metadata={"shot_id": sid, "act": act, "category": category},
                )
            )
        prev_act = act
        prev_category = category

        media_ref = build_media_reference(
            shot_id=sid,
            media_path=media_path,
            output_dir=output_dir,
            absolute_paths=absolute_paths,
            available_duration_sec=avail_dur,
            fps=fps,
        )

        clip_name = f"{sid} — {title}"
        v1_children.append(
            build_clip(
                name=clip_name,
                duration_frames=duration_frames,
                fps=fps,
                media_ref=media_ref,
                metadata=clip_meta,
                markers=markers,
            )
        )

        if has_audio:
            a1_children.append(
                build_clip(
                    name=clip_name,
                    duration_frames=duration_frames,
                    fps=fps,
                    media_ref=media_ref,
                    metadata={"shot_id": sid, "act": act, "category": category},
                )
            )
        else:
            a1_children.append(build_gap(duration_frames, fps))

    if missing_shots:
        raise FileNotFoundError(
            "Missing rendered clips (pass --no-missing-error for an offline rough-cut .otio): "
            + ", ".join(missing_shots)
        )

    timeline_name = str(data.get("project") or manifest_path.stem)
    otio_doc = {
        "OTIO_SCHEMA": "Timeline.1",
        "metadata": {
            "open_cinema": {
                "project": timeline_name,
                "manifest": manifest_path.resolve().as_posix(),
                "fps": fps,
                "shot_count": len(v1_children),
            }
        },
        "name": timeline_name,
        "global_start_time": rational_time(0.0, fps),
        "tracks": {
            "OTIO_SCHEMA": "Stack.1",
            "metadata": {},
            "name": "tracks",
            "source_range": None,
            "effects": [],
            "markers": [],
            "enabled": True,
            "children": [
                {
                    "OTIO_SCHEMA": "Track.1",
                    "metadata": {},
                    "name": "V1",
                    "source_range": None,
                    "effects": [],
                    "markers": [],
                    "enabled": True,
                    "kind": "Video",
                    "children": v1_children,
                },
                {
                    "OTIO_SCHEMA": "Track.1",
                    "metadata": {},
                    "name": "A1",
                    "source_range": None,
                    "effects": [],
                    "markers": [],
                    "enabled": True,
                    "kind": "Audio",
                    "children": a1_children,
                },
            ],
        },
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(otio_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return otio_doc


SUPPORTED_FORMATS = ("otio", "fcpxml", "fcp7xml")

RESOLUTION_PRESETS: dict[str, tuple[int, int]] = {
    "480p": (854, 480),
    "720p": (1280, 720),
    "768p": (1344, 768),
    "1080p": (1920, 1080),
    "1440p": (2560, 1440),
    "2160p": (3840, 2160),
    "4k": (3840, 2160),
}


def detect_format(output_path: Path, explicit_format: str | None = None) -> str:
    """Resolve export format from explicit --format or --output file extension."""
    if explicit_format:
        fmt = explicit_format.lower()
        if fmt not in SUPPORTED_FORMATS:
            raise ValueError(f"Unsupported format {explicit_format!r}; expected one of {SUPPORTED_FORMATS}")
        return fmt
    suffix = output_path.suffix.lower()
    if suffix == ".fcpxml":
        return "fcpxml"
    if suffix == ".xml":
        return "fcp7xml"
    return "otio"


def _parse_resolution(defaults: dict) -> tuple[int, int]:
    output_size = str(defaults.get("output_size") or "").strip().lower()
    m = re.match(r"^(\d+)\s*x\s*(\d+)$", output_size)
    if m:
        return int(m.group(1)), int(m.group(2))
    res_key = str(defaults.get("resolution") or "").strip().lower()
    if res_key in RESOLUTION_PRESETS:
        return RESOLUTION_PRESETS[res_key]
    return 1920, 1080


def _rational_fps_spec(fps: float) -> tuple[Fraction, int, bool, str]:
    """Return (frame_duration_sec, timebase, ntsc, fcpxml_frame_duration)."""
    ntsc_rates = [
        (24000 / 1001, Fraction(1001, 24000), 24),
        (30000 / 1001, Fraction(1001, 30000), 30),
        (60000 / 1001, Fraction(1001, 60000), 60),
    ]
    for target, frac, tb in ntsc_rates:
        if abs(fps - target) < 0.01:
            return frac, tb, True, f"{frac.numerator}/{frac.denominator}s"

    tb = max(1, int(round(fps)))
    frac = Fraction(1, tb)
    return frac, tb, False, f"100/{tb * 100}s"


def _fmt_fcpxml_time(frac: Fraction) -> str:
    if frac == 0:
        return "0s"
    return f"{frac.numerator}/{frac.denominator}s"


def _parse_fcpxml_time(val: str) -> Fraction:
    s = val.strip()
    if not s.endswith("s"):
        raise ValueError(f"Invalid FCPXML time string (missing 's'): {val!r}")
    body = s[:-1]
    return Fraction(body)


def _to_file_url(path: Path, localhost: bool = False) -> str:
    resolved = path.resolve()
    if not localhost:
        return resolved.as_uri()
    posix = resolved.as_posix()
    if not posix.startswith("/"):
        posix = "/" + posix
    return "file://localhost" + urllib.parse.quote(posix, safe="/:")


def _extract_dialogue(prompt: str | None) -> str:
    if not prompt:
        return ""
    lines = [re.sub(r"\s+", " ", m).strip() for m in re.findall(r"<d>(.*?)</d>", prompt, re.DOTALL)]
    return " ".join(line for line in lines if line)


def _prompt_excerpt(prompt: str | None, max_len: int = 160) -> str:
    if not prompt:
        return ""
    clean = re.sub(r"\s+", " ", prompt).strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 3].rstrip() + "..."


def _collect_manifest_shots(
    manifest_path: Path,
    clips_dir: Path | None,
    staged_dir: Path | None,
    no_missing_error: bool,
) -> tuple[dict, float, tuple[int, int], list[dict]]:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_dir = manifest_path.resolve().parent
    defaults = data.get("defaults") or {}
    fps = float(defaults.get("fps", 24.0))
    width, height = _parse_resolution(defaults)

    resolved_clips_dir = (clips_dir or (manifest_dir / "renders" / "clips")).resolve()
    resolved_staged_dir = (staged_dir or (manifest_dir / "renders" / "staged")).resolve()

    shots: list[dict] = data.get("shots", [])
    if not shots:
        raise ValueError(f"Manifest contains zero shots: {manifest_path}")

    missing_shots: list[str] = []
    collected: list[dict] = []

    for shot in shots:
        sid = str(shot["id"])
        act = int(shot.get("act", 0))
        title = str(shot.get("title", sid))
        category = str(shot.get("category", "cinematic"))
        mode = str(shot.get("mode", ""))
        duration_sec = float(shot.get("duration_sec", 0))
        prompt = shot.get("prompt")
        title_card = shot.get("title_card") if isinstance(shot.get("title_card"), dict) else None

        media_path = resolve_shot_media(sid, resolved_staged_dir, resolved_clips_dir)
        if media_path is None:
            if not no_missing_error:
                missing_shots.append(sid)
                continue
            avail_dur = duration_sec
            has_audio = category != "title_card"
            placeholder_path = resolved_clips_dir / f"{sid}.mp4"
        else:
            avail_dur, has_audio = probe_media(media_path, duration_sec)
            placeholder_path = media_path

        collected.append(
            {
                "id": sid,
                "act": act,
                "title": title,
                "category": category,
                "mode": mode,
                "duration_sec": duration_sec,
                "avail_dur_sec": max(avail_dur, duration_sec),
                "has_audio": has_audio,
                "media_path": media_path,
                "uri_path": placeholder_path,
                "prompt": prompt,
                "title_card": title_card,
                "dialogue": _extract_dialogue(prompt),
                "prompt_excerpt": _prompt_excerpt(prompt),
            }
        )

    if missing_shots:
        raise FileNotFoundError(
            "Missing rendered clips (pass --no-missing-error for an offline rough-cut): "
            + ", ".join(missing_shots)
        )

    return data, fps, (width, height), collected


def validate_xml_export(
    xml_text: str,
    fmt: str,
    expected_clip_count: int | None = None,
    expected_duration_sec: float | None = None,
) -> dict:
    """Parse generated FCPXML or FCP7 XML and assert clip count and timeline duration match."""
    root = ET.fromstring(xml_text)

    if fmt == "fcpxml":
        if root.tag != "fcpxml" or root.attrib.get("version") != "1.11":
            raise ValueError(f"Expected <fcpxml version='1.11'>, got <{root.tag} version={root.attrib.get('version')!r}>")
        seq = root.find(".//sequence")
        spine = root.find(".//sequence/spine")
        if seq is None or spine is None:
            raise ValueError("FCPXML missing <sequence> or <spine>")

        spine_clips = [c for c in list(spine) if c.tag in ("asset-clip", "title")]
        clip_count = len(spine_clips)
        summed_dur = sum((_parse_fcpxml_time(c.attrib["duration"]) for c in spine_clips), Fraction(0))
        seq_dur = _parse_fcpxml_time(seq.attrib["duration"])
        if summed_dur != seq_dur:
            raise ValueError(f"FCPXML sequence duration {seq_dur} != sum of spine clips {summed_dur}")
        total_dur_sec = float(summed_dur)

    elif fmt == "fcp7xml":
        if root.tag != "xmeml" or root.attrib.get("version") != "5":
            raise ValueError(f"Expected <xmeml version='5'>, got <{root.tag} version={root.attrib.get('version')!r}>")
        seq = root.find("./sequence")
        if seq is None:
            raise ValueError("FCP7 XML missing <sequence>")
        seq_dur_el = seq.find("./duration")
        tb_el = seq.find("./rate/timebase")
        ntsc_el = seq.find("./rate/ntsc")
        if seq_dur_el is None or tb_el is None:
            raise ValueError("FCP7 XML <sequence> missing <duration> or <rate>/<timebase>")

        seq_frames = int(seq_dur_el.text or "0")
        tb = int(tb_el.text or "24")
        is_ntsc = (ntsc_el is not None and (ntsc_el.text or "").strip().upper() == "TRUE")
        frame_dur = Fraction(1001, tb * 1000) if is_ntsc else Fraction(1, tb)

        v_track = seq.find("./media/video/track")
        if v_track is None:
            raise ValueError("FCP7 XML missing <media>/<video>/<track>")
        clipitems = v_track.findall("./clipitem")
        clip_count = len(clipitems)
        summed_frames = 0
        for ci in clipitems:
            start_f = int((ci.findtext("./start") or "0").strip())
            end_f = int((ci.findtext("./end") or "0").strip())
            summed_frames += end_f - start_f
        if summed_frames != seq_frames:
            raise ValueError(f"FCP7 XML sequence duration {seq_frames}f != sum of clipitems {summed_frames}f")
        total_dur_sec = float(Fraction(seq_frames) * frame_dur)

    else:
        raise ValueError(f"validate_xml_export only supports fcpxml/fcp7xml, got {fmt!r}")

    if expected_clip_count is not None and clip_count != expected_clip_count:
        raise ValueError(f"{fmt} clip count {clip_count} != expected {expected_clip_count}")
    if expected_duration_sec is not None and abs(total_dur_sec - expected_duration_sec) > 0.05:
        raise ValueError(f"{fmt} duration {total_dur_sec:.3f}s != expected {expected_duration_sec:.3f}s")

    return {"format": fmt, "clip_count": clip_count, "duration_sec": total_dur_sec}


def export_fcpxml(
    manifest_path: Path,
    output_path: Path,
    clips_dir: Path | None = None,
    staged_dir: Path | None = None,
    no_missing_error: bool = False,
) -> dict:
    """Export manifest.json to Final Cut Pro X FCPXML v1.11."""
    data, fps, (width, height), shots = _collect_manifest_shots(
        manifest_path, clips_dir, staged_dir, no_missing_error
    )
    frame_dur, tb, _ntsc, frame_dur_str = _rational_fps_spec(fps)
    timeline_name = str(data.get("project") or manifest_path.stem)

    root = ET.Element("fcpxml", {"version": "1.11"})
    resources = ET.SubElement(root, "resources")
    ET.SubElement(
        resources,
        "format",
        {
            "id": "r1",
            "name": f"FFVideoFormat{height}p{tb}",
            "frameDuration": frame_dur_str,
            "width": str(width),
            "height": str(height),
        },
    )
    ET.SubElement(
        resources,
        "effect",
        {
            "id": "r_title",
            "name": "Basic Title",
            "uid": ".../Titles.localized/Bumper:Opener.localized/Basic Title.localized/Basic Title.moti",
        },
    )

    asset_ids: dict[str, str] = {}
    res_counter = 2
    for shot in shots:
        if shot["category"] == "title_card" and shot["media_path"] is None:
            continue
        rid = f"r{res_counter}"
        res_counter += 1
        asset_ids[shot["id"]] = rid
        avail_frames = max(1, int(round(shot["avail_dur_sec"] * fps)))
        avail_frac = Fraction(avail_frames) * frame_dur
        file_uri = _to_file_url(shot["uri_path"], localhost=False)
        asset_el = ET.SubElement(
            resources,
            "asset",
            {
                "id": rid,
                "name": shot["uri_path"].name,
                "uid": f"open-cinema-{shot['id']}",
                "src": file_uri,
                "start": "0s",
                "duration": _fmt_fcpxml_time(avail_frac),
                "hasVideo": "1",
                "hasAudio": "1" if shot["has_audio"] else "0",
                "format": "r1",
            },
        )
        ET.SubElement(asset_el, "media-rep", {"kind": "original-media", "src": file_uri})

    total_frames = sum(max(1, int(round(s["duration_sec"] * fps))) for s in shots)
    total_frac = Fraction(total_frames) * frame_dur

    library = ET.SubElement(root, "library")
    event = ET.SubElement(library, "event", {"name": timeline_name})
    project = ET.SubElement(event, "project", {"name": timeline_name})
    sequence = ET.SubElement(
        project,
        "sequence",
        {
            "format": "r1",
            "duration": _fmt_fcpxml_time(total_frac),
            "tcStart": "0s",
            "tcFormat": "NDF",
            "audioLayout": "stereo",
            "audioRate": "48k",
        },
    )
    spine = ET.SubElement(sequence, "spine")

    offset_frac = Fraction(0)
    for idx, shot in enumerate(shots, start=1):
        dur_frames = max(1, int(round(shot["duration_sec"] * fps)))
        dur_frac = Fraction(dur_frames) * frame_dur
        dur_str = _fmt_fcpxml_time(dur_frac)
        offset_str = _fmt_fcpxml_time(offset_frac)
        clip_name = f"{shot['id']} — {shot['title']}"

        if shot["category"] == "title_card":
            tc = shot["title_card"] or {}
            headline = str(tc.get("headline") or shot["title"])
            clip_el = ET.SubElement(
                spine,
                "title",
                {
                    "ref": "r_title",
                    "name": clip_name,
                    "offset": offset_str,
                    "duration": dur_str,
                    "start": "0s",
                },
            )
            ts_id = f"ts_title_{idx}"
            text_el = ET.SubElement(clip_el, "text")
            ts_el = ET.SubElement(text_el, "text-style", {"ref": ts_id})
            ts_el.text = headline
            ts_def = ET.SubElement(clip_el, "text-style-def", {"id": ts_id})
            ET.SubElement(
                ts_def,
                "text-style",
                {
                    "font": "Helvetica",
                    "fontSize": "64",
                    "fontColor": "1 1 1 1",
                    "alignment": "center",
                },
            )
        else:
            clip_el = ET.SubElement(
                spine,
                "asset-clip",
                {
                    "ref": asset_ids[shot["id"]],
                    "offset": offset_str,
                    "name": clip_name,
                    "duration": dur_str,
                    "start": "0s",
                    "tcFormat": "NDF",
                    "format": "r1",
                },
            )

        marker_note = shot["prompt_excerpt"] or f"{shot['id']}: {shot['title']} ({shot['mode']})"
        ET.SubElement(
            clip_el,
            "marker",
            {
                "start": "0s",
                "duration": frame_dur_str,
                "value": f"Act {shot['act']} | {shot['category']} | {shot['title']}",
                "note": marker_note,
            },
        )
        ET.SubElement(
            clip_el,
            "keyword",
            {
                "start": "0s",
                "duration": dur_str,
                "value": f"Act {shot['act']}, {shot['category']}",
            },
        )
        if shot["dialogue"]:
            cap_ts_id = f"ts_cap_{idx}"
            cap_el = ET.SubElement(
                clip_el,
                "caption",
                {
                    "role": "iTT",
                    "name": f"{shot['id']} Dialogue",
                    "offset": "0s",
                    "duration": dur_str,
                    "start": "0s",
                },
            )
            cap_text = ET.SubElement(cap_el, "text")
            cap_ts = ET.SubElement(cap_text, "text-style", {"ref": cap_ts_id})
            cap_ts.text = shot["dialogue"]
            cap_def = ET.SubElement(cap_el, "text-style-def", {"id": cap_ts_id})
            ET.SubElement(
                cap_def,
                "text-style",
                {"font": "Helvetica", "fontSize": "36", "alignment": "center"},
            )

        offset_frac += dur_frac

    ET.indent(root, space="  ")
    xml_body = ET.tostring(root, encoding="unicode")
    xml_text = f'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n{xml_body}\n'

    expected_sec = sum(s["duration_sec"] for s in shots)
    stats = validate_xml_export(
        xml_text, "fcpxml", expected_clip_count=len(shots), expected_duration_sec=expected_sec
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(xml_text, encoding="utf-8")
    return stats


def _add_rate_el(parent: ET.Element, timebase: int, ntsc: bool) -> ET.Element:
    rate = ET.SubElement(parent, "rate")
    ET.SubElement(rate, "timebase").text = str(timebase)
    ET.SubElement(rate, "ntsc").text = "TRUE" if ntsc else "FALSE"
    return rate


def export_fcp7xml(
    manifest_path: Path,
    output_path: Path,
    clips_dir: Path | None = None,
    staged_dir: Path | None = None,
    no_missing_error: bool = False,
) -> dict:
    """Export manifest.json to Premiere Pro / DaVinci Resolve FCP7 XML (xmeml v5)."""
    data, fps, (width, height), shots = _collect_manifest_shots(
        manifest_path, clips_dir, staged_dir, no_missing_error
    )
    _frame_dur, tb, ntsc, _frame_dur_str = _rational_fps_spec(fps)
    timeline_name = str(data.get("project") or manifest_path.stem)

    total_frames = sum(max(1, int(round(s["duration_sec"] * fps))) for s in shots)

    root = ET.Element("xmeml", {"version": "5"})
    seq = ET.SubElement(root, "sequence", {"id": "sequence-1"})
    ET.SubElement(seq, "name").text = timeline_name
    ET.SubElement(seq, "duration").text = str(total_frames)
    _add_rate_el(seq, tb, ntsc)

    tc = ET.SubElement(seq, "timecode")
    _add_rate_el(tc, tb, ntsc)
    ET.SubElement(tc, "string").text = "00:00:00:00"
    ET.SubElement(tc, "frame").text = "0"
    ET.SubElement(tc, "displayformat").text = "NDF"

    media = ET.SubElement(seq, "media")
    video = ET.SubElement(media, "video")
    v_fmt = ET.SubElement(video, "format")
    v_sc = ET.SubElement(v_fmt, "samplecharacteristics")
    _add_rate_el(v_sc, tb, ntsc)
    ET.SubElement(v_sc, "width").text = str(width)
    ET.SubElement(v_sc, "height").text = str(height)
    ET.SubElement(v_sc, "anamorphic").text = "FALSE"
    ET.SubElement(v_sc, "pixelaspectratio").text = "square"
    ET.SubElement(v_sc, "fielddominance").text = "none"
    v_track = ET.SubElement(video, "track")

    audio = ET.SubElement(media, "audio")
    ET.SubElement(audio, "numOutputChannels").text = "2"
    a_fmt = ET.SubElement(audio, "format")
    a_sc = ET.SubElement(a_fmt, "samplecharacteristics")
    ET.SubElement(a_sc, "depth").text = "16"
    ET.SubElement(a_sc, "samplerate").text = "48000"
    a_track_l = ET.SubElement(audio, "track")
    a_track_r = ET.SubElement(audio, "track")

    cursor_frame = 0
    for idx, shot in enumerate(shots, start=1):
        dur_frames = max(1, int(round(shot["duration_sec"] * fps)))
        avail_frames = max(dur_frames, int(round(shot["avail_dur_sec"] * fps)))
        start_f = cursor_frame
        end_f = cursor_frame + dur_frames
        cursor_frame = end_f

        clip_name = f"{shot['id']} — {shot['title']}"
        v_id = f"clipitem-v-{idx}"
        a1_id = f"clipitem-a1-{idx}"
        a2_id = f"clipitem-a2-{idx}"
        file_id = f"file-{idx}"
        master_id = f"masterclip-{idx}"
        pathurl = _to_file_url(shot["uri_path"], localhost=True)

        v_clip = ET.SubElement(v_track, "clipitem", {"id": v_id})
        ET.SubElement(v_clip, "masterclipid").text = master_id
        ET.SubElement(v_clip, "name").text = clip_name
        ET.SubElement(v_clip, "enabled").text = "TRUE"
        ET.SubElement(v_clip, "duration").text = str(avail_frames)
        _add_rate_el(v_clip, tb, ntsc)
        ET.SubElement(v_clip, "start").text = str(start_f)
        ET.SubElement(v_clip, "end").text = str(end_f)
        ET.SubElement(v_clip, "in").text = "0"
        ET.SubElement(v_clip, "out").text = str(dur_frames)

        file_el = ET.SubElement(v_clip, "file", {"id": file_id})
        ET.SubElement(file_el, "name").text = shot["uri_path"].name
        ET.SubElement(file_el, "pathurl").text = pathurl
        _add_rate_el(file_el, tb, ntsc)
        ET.SubElement(file_el, "duration").text = str(avail_frames)
        f_media = ET.SubElement(file_el, "media")
        f_vid = ET.SubElement(f_media, "video")
        f_vsc = ET.SubElement(f_vid, "samplecharacteristics")
        ET.SubElement(f_vsc, "width").text = str(width)
        ET.SubElement(f_vsc, "height").text = str(height)
        if shot["has_audio"]:
            f_aud = ET.SubElement(f_media, "audio")
            f_asc = ET.SubElement(f_aud, "samplecharacteristics")
            ET.SubElement(f_asc, "depth").text = "16"
            ET.SubElement(f_asc, "samplerate").text = "48000"

        color_label = CATEGORY_MARKER_COLORS.get(shot["category"], "WHITE")
        marker_el = ET.SubElement(v_clip, "marker")
        ET.SubElement(marker_el, "comment").text = (
            f"[{color_label}] {shot['prompt_excerpt'] or shot['title']}"
        )
        ET.SubElement(marker_el, "name").text = f"Act {shot['act']} — {shot['category']}"
        ET.SubElement(marker_el, "in").text = "0"
        ET.SubElement(marker_el, "out").text = "-1"

        if shot["has_audio"]:
            link_specs = [
                (v_clip, [("video", 1, v_id), ("audio", 1, a1_id), ("audio", 2, a2_id)]),
            ]
            for track_idx, (a_track, a_id) in enumerate(((a_track_l, a1_id), (a_track_r, a2_id)), start=1):
                a_clip = ET.SubElement(a_track, "clipitem", {"id": a_id})
                ET.SubElement(a_clip, "masterclipid").text = master_id
                ET.SubElement(a_clip, "name").text = clip_name
                ET.SubElement(a_clip, "enabled").text = "TRUE"
                ET.SubElement(a_clip, "duration").text = str(avail_frames)
                _add_rate_el(a_clip, tb, ntsc)
                ET.SubElement(a_clip, "start").text = str(start_f)
                ET.SubElement(a_clip, "end").text = str(end_f)
                ET.SubElement(a_clip, "in").text = "0"
                ET.SubElement(a_clip, "out").text = str(dur_frames)
                ET.SubElement(a_clip, "file", {"id": file_id})
                st = ET.SubElement(a_clip, "sourcetrack")
                ET.SubElement(st, "mediatype").text = "audio"
                ET.SubElement(st, "trackindex").text = str(track_idx)
                link_specs.append((a_clip, [("video", 1, v_id), ("audio", 1, a1_id), ("audio", 2, a2_id)]))

            for parent_clip, links in link_specs:
                for mtype, tidx, ref_id in links:
                    lnk = ET.SubElement(parent_clip, "link")
                    ET.SubElement(lnk, "linkclipref").text = ref_id
                    ET.SubElement(lnk, "mediatype").text = mtype
                    ET.SubElement(lnk, "trackindex").text = str(tidx)
                    ET.SubElement(lnk, "clipindex").text = str(idx)

    ET.indent(root, space="  ")
    xml_body = ET.tostring(root, encoding="unicode")
    xml_text = f'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n{xml_body}\n'

    expected_sec = sum(s["duration_sec"] for s in shots)
    stats = validate_xml_export(
        xml_text, "fcp7xml", expected_clip_count=len(shots), expected_duration_sec=expected_sec
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(xml_text, encoding="utf-8")
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export an open-cinema-skills manifest.json to OpenTimelineIO (.otio), FCPXML (.fcpxml), or FCP7 XML (.xml)."
    )
    parser.add_argument("manifest", type=Path, help="Path to manifest.json")
    parser.add_argument("--output", "-o", type=Path, required=True, help="Output timeline file path (.otio, .fcpxml, or .xml)")
    parser.add_argument(
        "--format",
        choices=SUPPORTED_FORMATS,
        default=None,
        help="Timeline export format (default: auto-detect from --output extension: .fcpxml -> fcpxml, .xml -> fcp7xml, else otio)",
    )
    parser.add_argument(
        "--clips-dir",
        type=Path,
        default=None,
        help="Directory holding raw <shot_id>.mp4 clips (default: <manifest_dir>/renders/clips)",
    )
    parser.add_argument(
        "--staged-dir",
        type=Path,
        default=None,
        help="Directory holding staged <shot_id>.mp4 clips with HUDs/title cards (default: <manifest_dir>/renders/staged)",
    )
    parser.add_argument(
        "--absolute-paths",
        action="store_true",
        help="Write file:// URIs instead of paths relative to the output .otio directory",
    )
    parser.add_argument(
        "--no-missing-error",
        action="store_true",
        help="Allow exporting an editorial rough-cut timeline when shots are not yet rendered",
    )
    args = parser.parse_args()

    try:
        fmt = detect_format(args.output, args.format)
        if fmt == "otio":
            doc = export_otio(
                manifest_path=args.manifest,
                output_path=args.output,
                clips_dir=args.clips_dir,
                staged_dir=args.staged_dir,
                absolute_paths=args.absolute_paths,
                no_missing_error=args.no_missing_error,
            )
            v1_count = len(doc["tracks"]["children"][0]["children"])
        elif fmt == "fcpxml":
            stats = export_fcpxml(
                manifest_path=args.manifest,
                output_path=args.output,
                clips_dir=args.clips_dir,
                staged_dir=args.staged_dir,
                no_missing_error=args.no_missing_error,
            )
            v1_count = stats["clip_count"]
        else:
            stats = export_fcp7xml(
                manifest_path=args.manifest,
                output_path=args.output,
                clips_dir=args.clips_dir,
                staged_dir=args.staged_dir,
                no_missing_error=args.no_missing_error,
            )
            v1_count = stats["clip_count"]
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Exported {v1_count} shots ({fmt}) to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
