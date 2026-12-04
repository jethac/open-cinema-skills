#!/usr/bin/env python3
"""Export an open-cinema-skills manifest.json to a spec-compliant OpenTimelineIO (.otio) file.

Stdlib-only Python 3.11 + ffprobe (no external opentimelineio package required).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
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


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export an open-cinema-skills manifest.json to OpenTimelineIO (.otio)."
    )
    parser.add_argument("manifest", type=Path, help="Path to manifest.json")
    parser.add_argument("--output", "-o", type=Path, required=True, help="Output .otio file path")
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
        help="Allow exporting an editorial rough-cut .otio using MissingReference.1 for unrendered shots",
    )
    args = parser.parse_args()

    try:
        doc = export_otio(
            manifest_path=args.manifest,
            output_path=args.output,
            clips_dir=args.clips_dir,
            staged_dir=args.staged_dir,
            absolute_paths=args.absolute_paths,
            no_missing_error=args.no_missing_error,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    v1_count = len(doc["tracks"]["children"][0]["children"])
    print(f"Exported {v1_count} shots to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
