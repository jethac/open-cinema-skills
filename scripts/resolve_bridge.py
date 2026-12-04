#!/usr/bin/env python3
"""Local DaVinci Resolve Scripting API bridge for open-cinema-skills.

Provides zero-lock-in playhead generation (local Ctrl+J equivalent), timeline
status inspection, OTIO import/fallback, and marker-to-manifest review sync.
Stdlib-only Python 3.11+ with deterministic --mock mode for offline CI/testing.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent

MARKER_COLOR_CATEGORIES = {
    "red": "reshoot",
    "rose": "reshoot",
    "pink": "reshoot",
    "yellow": "revise",
    "lemon": "revise",
    "sand": "revise",
    "green": "approved",
    "mint": "approved",
    "blue": "note",
    "cyan": "note",
    "cobalt": "note",
    "purple": "note",
    "lavender": "note",
    "fuchsia": "note",
    "cream": "note",
    "cocoa": "note",
}


def default_mock_state_path() -> Path:
    return Path(tempfile.gettempdir()) / "open_cinema_resolve_mock.json"


def default_mock_state() -> dict[str, Any]:
    return {
        "project": "OpenCinema Project",
        "timeline": "Main Timeline",
        "fps": 24.0,
        "width": 1920,
        "height": 1080,
        "active_video_track": 1,
        "playhead_frame": 0,
        "media_pool": {
            "OpenCinema": [],
        },
        "timeline_clips": [],
        "markers": [],
    }


def frame_to_timecode(frame: int, fps: float) -> str:
    tb = max(1, round(fps))
    f = max(0, int(frame))
    ff = f % tb
    total_sec = f // tb
    ss = total_sec % 60
    mm = (total_sec // 60) % 60
    hh = total_sec // 3600
    return f"{hh:02d}:{mm:02d}:{ss:02d}:{ff:02d}"


def timecode_to_frame(tc: str, fps: float) -> int:
    parts = re.split(r"[:;]", tc.strip())
    if len(parts) != 4:
        return 0
    try:
        hh, mm, ss, ff = (int(p) for p in parts)
    except ValueError:
        return 0
    tb = max(1, round(fps))
    return ((hh * 3600) + (mm * 60) + ss) * tb + ff


def discover_resolve_script_paths() -> tuple[list[Path], list[Path]]:
    """Return candidate (module_dirs, library_files) for DaVinciResolveScript."""
    module_dirs: list[Path] = []
    lib_files: list[Path] = []

    env_api = os.environ.get("RESOLVE_SCRIPT_API")
    if env_api:
        module_dirs.append(Path(env_api) / "Modules")
    env_lib = os.environ.get("RESOLVE_SCRIPT_LIB")
    if env_lib:
        lib_files.append(Path(env_lib))

    system = platform.system()
    if system == "Windows":
        prog_data = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData"))
        prog_files = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
        module_dirs.append(
            prog_data
            / "Blackmagic Design"
            / "DaVinci Resolve"
            / "Support"
            / "Developer"
            / "Scripting"
            / "Modules"
        )
        lib_files.append(prog_files / "Blackmagic Design" / "DaVinci Resolve" / "fusionscript.dll")
    elif system == "Darwin":
        module_dirs.append(
            Path("/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting/Modules")
        )
        lib_files.append(
            Path("/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so")
        )
    else:
        module_dirs.extend(
            [
                Path("/opt/resolve/Developer/Scripting/Modules"),
                Path("/home/resolve/Developer/Scripting/Modules"),
            ]
        )
        lib_files.extend(
            [
                Path("/opt/resolve/libs/Fusion/fusionscript.so"),
                Path("/home/resolve/libs/Fusion/fusionscript.so"),
            ]
        )

    return module_dirs, lib_files


def load_resolve_app() -> Any:
    """Discover and connect to a running DaVinci Resolve instance."""
    module_dirs, lib_files = discover_resolve_script_paths()
    for d in module_dirs:
        if d.is_dir() and str(d) not in sys.path:
            sys.path.insert(0, str(d))
    if not os.environ.get("RESOLVE_SCRIPT_LIB"):
        for lib in lib_files:
            if lib.exists():
                os.environ["RESOLVE_SCRIPT_LIB"] = str(lib)
                break

    try:
        import DaVinciResolveScript as dvr  # type: ignore[import-not-found]
    except ImportError as exc:
        searched = ", ".join(str(p) for p in module_dirs)
        raise RuntimeError(
            "Could not import DaVinciResolveScript. "
            f"Searched: [{searched}]. Ensure DaVinci Resolve is installed or pass --mock for offline mode."
        ) from exc

    resolve = dvr.scriptapp("Resolve")
    if resolve is None:
        raise RuntimeError(
            "DaVinci Resolve is not running or external scripting is disabled. "
            "Enable Preferences -> System -> General -> External scripting using 'Local', or pass --mock."
        )
    return resolve


class MockResolveSession:
    """Deterministic simulated DaVinci Resolve session backed by a JSON state file."""

    def __init__(self, state_path: Path | None = None) -> None:
        self.state_path = (state_path or default_mock_state_path()).resolve()
        if self.state_path.exists():
            self.state = json.loads(self.state_path.read_text(encoding="utf-8"))
        else:
            self.state = default_mock_state()
            self._save()

    def _save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp.json")
        tmp.write_text(json.dumps(self.state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(self.state_path)

    def get_status(self) -> dict[str, Any]:
        fps = float(self.state.get("fps", 24.0))
        frame = int(self.state.get("playhead_frame", 0))
        width = int(self.state.get("width", 1920))
        height = int(self.state.get("height", 1080))
        return {
            "mode": "mock",
            "mock_state": str(self.state_path),
            "project": self.state.get("project", "OpenCinema Project"),
            "timeline": self.state.get("timeline", "Main Timeline"),
            "fps": fps,
            "width": width,
            "height": height,
            "resolution": f"{width}x{height}",
            "active_video_track": int(self.state.get("active_video_track", 1)),
            "playhead_frame": frame,
            "playhead_timecode": frame_to_timecode(frame, fps),
            "timeline_clip_count": len(self.state.get("timeline_clips", [])),
            "marker_count": len(self.state.get("markers", [])),
        }

    def insert_generated_clip(
        self,
        media_path: Path,
        bin_name: str,
        track_index: int,
        frame: int,
        duration_frames: int,
        clip_color: str,
        marker_name: str,
        marker_note: str,
        marker_custom_data: str,
    ) -> dict[str, Any]:
        pool = self.state.setdefault("media_pool", {})
        bin_items = pool.setdefault(bin_name, [])
        item_entry = {
            "name": media_path.name,
            "path": str(media_path),
            "bin": bin_name,
        }
        bin_items.append(item_entry)

        clip_entry = {
            "name": media_path.name,
            "path": str(media_path),
            "track": track_index,
            "start_frame": frame,
            "duration_frames": duration_frames,
            "color": clip_color,
        }
        self.state.setdefault("timeline_clips", []).append(clip_entry)
        self.state.setdefault("markers", []).append(
            {
                "frame": frame,
                "color": clip_color,
                "name": marker_name,
                "note": marker_note,
                "duration": 1,
                "customData": marker_custom_data,
            }
        )
        self._save()
        return {"media_pool_item": item_entry, "timeline_clip": clip_entry}

    def import_otio(self, otio_doc: dict[str, Any], otio_path: Path, bin_name: str, timeline_name: str | None) -> dict[str, Any]:
        meta = (otio_doc.get("metadata") or {}).get("open_cinema") or {}
        fps = float(meta.get("fps") or (otio_doc.get("global_start_time") or {}).get("rate") or self.state.get("fps", 24.0))
        tl_name = timeline_name or otio_doc.get("name") or otio_path.stem

        tracks = ((otio_doc.get("tracks") or {}).get("children")) or []
        v1 = next((t for t in tracks if t.get("kind") == "Video" or t.get("name") == "V1"), None)
        clips_imported: list[dict[str, Any]] = []
        markers_imported: list[dict[str, Any]] = []
        cursor = 0

        if v1:
            for idx, child in enumerate(v1.get("children") or [], start=1):
                sr = child.get("source_range") or {}
                dur_frames = int(round(((sr.get("duration") or {}).get("value")) or 0))
                if child.get("OTIO_SCHEMA", "").startswith("Clip"):
                    refs = child.get("media_references") or {}
                    active_key = child.get("active_media_reference_key", "DEFAULT_MEDIA")
                    ref = refs.get(active_key) or {}
                    target = ref.get("target_url", "")
                    clips_imported.append(
                        {
                            "name": child.get("name", f"clip_{idx}"),
                            "path": target,
                            "track": 1,
                            "start_frame": cursor,
                            "duration_frames": dur_frames,
                        }
                    )
                    for m in child.get("markers") or []:
                        m_start = int(round((((m.get("marked_range") or {}).get("start_time") or {}).get("value")) or 0))
                        markers_imported.append(
                            {
                                "frame": cursor + m_start,
                                "color": str(m.get("color", "Blue")).title(),
                                "name": m.get("name", ""),
                                "note": m.get("comment", ""),
                                "duration": 1,
                                "customData": json.dumps((m.get("metadata") or {}).get("open_cinema") or {}),
                            }
                        )
                cursor += dur_frames

        self.state["timeline"] = tl_name
        self.state["fps"] = fps
        self.state.setdefault("media_pool", {}).setdefault(bin_name, []).extend(
            {"name": c["name"], "path": c["path"], "bin": bin_name} for c in clips_imported
        )
        self.state["timeline_clips"] = clips_imported
        self.state["markers"] = markers_imported
        self._save()
        return {
            "status": "imported",
            "mode": "mock",
            "timeline": tl_name,
            "fps": fps,
            "bin": bin_name,
            "clips_imported": len(clips_imported),
            "markers_imported": len(markers_imported),
        }

    def get_markers(self) -> dict[int, dict[str, Any]]:
        out: dict[int, dict[str, Any]] = {}
        for m in self.state.get("markers", []):
            out[int(m["frame"])] = {
                "color": m.get("color", "Blue"),
                "duration": int(m.get("duration", 1)),
                "name": m.get("name", ""),
                "note": m.get("note", ""),
                "customData": m.get("customData", ""),
            }
        return out


class LiveResolveSession:
    """Live DaVinci Resolve Scripting API session."""

    def __init__(self) -> None:
        self.resolve = load_resolve_app()
        self.pm = self.resolve.GetProjectManager()
        self.project = self.pm.GetCurrentProject()
        if self.project is None:
            raise RuntimeError("No active DaVinci Resolve project is open.")
        self.media_pool = self.project.GetMediaPool()

    def _require_timeline(self) -> Any:
        timeline = self.project.GetCurrentTimeline()
        if timeline is None:
            raise RuntimeError("No active timeline in the current DaVinci Resolve project.")
        return timeline

    def get_status(self) -> dict[str, Any]:
        timeline = self._require_timeline()
        fps = float(timeline.GetSetting("timelineFrameRate") or self.project.GetSetting("timelineFrameRate") or 24.0)
        width = int(timeline.GetSetting("timelineResolutionWidth") or self.project.GetSetting("timelineResolutionWidth") or 1920)
        height = int(timeline.GetSetting("timelineResolutionHeight") or self.project.GetSetting("timelineResolutionHeight") or 1080)
        tc = str(timeline.GetCurrentTimecode() or "00:00:00:00")
        frame = timecode_to_frame(tc, fps)
        markers = timeline.GetMarkers() or {}
        track_count = int(timeline.GetTrackCount("video") or 1)
        items = timeline.GetItemListInTrack("video", 1) or []
        return {
            "mode": "live",
            "project": self.project.GetName(),
            "timeline": timeline.GetName(),
            "fps": fps,
            "width": width,
            "height": height,
            "resolution": f"{width}x{height}",
            "active_video_track": 1 if track_count >= 1 else 0,
            "playhead_frame": frame,
            "playhead_timecode": tc,
            "timeline_clip_count": len(items),
            "marker_count": len(markers),
        }

    def _ensure_bin(self, bin_name: str) -> Any:
        root = self.media_pool.GetRootFolder()
        for sub in root.GetSubFolderList() or []:
            if sub.GetName() == bin_name:
                self.media_pool.SetCurrentFolder(sub)
                return sub
        created = self.media_pool.AddSubFolder(root, bin_name)
        if created is not None:
            self.media_pool.SetCurrentFolder(created)
            return created
        self.media_pool.SetCurrentFolder(root)
        return root

    def insert_generated_clip(
        self,
        media_path: Path,
        bin_name: str,
        track_index: int,
        frame: int,
        duration_frames: int,
        clip_color: str,
        marker_name: str,
        marker_note: str,
        marker_custom_data: str,
    ) -> dict[str, Any]:
        timeline = self._require_timeline()
        self._ensure_bin(bin_name)
        imported = self.media_pool.ImportMedia([str(media_path.resolve())])
        if not imported:
            raise RuntimeError(f"Resolve Media Pool failed to import {media_path}")
        mp_item = imported[0]

        clip_info = {
            "mediaPoolItem": mp_item,
            "trackIndex": int(track_index),
            "recordFrame": int(frame),
        }
        appended = self.media_pool.AppendToTimeline([clip_info])
        if not appended:
            # Fallback for Resolve builds that ignore recordFrame dicts on AppendToTimeline
            appended = self.media_pool.AppendToTimeline([mp_item])

        if appended:
            try:
                appended[0].SetClipColor(clip_color)
            except Exception:
                pass

        timeline.AddMarker(int(frame), clip_color, marker_name, marker_note, 1, marker_custom_data)
        return {
            "media_pool_item": mp_item.GetName(),
            "timeline_items_added": len(appended) if appended else 0,
        }

    def import_otio(self, otio_doc: dict[str, Any], otio_path: Path, bin_name: str, timeline_name: str | None) -> dict[str, Any]:
        tl_name = timeline_name or otio_doc.get("name") or otio_path.stem
        import_opts = {
            "timelineName": tl_name,
            "importSourceClips": True,
        }
        try:
            tl = self.media_pool.ImportTimelineFromFile(str(otio_path.resolve()), import_opts)
        except Exception:
            tl = None

        if tl is not None:
            return {
                "status": "imported",
                "mode": "live",
                "timeline": tl.GetName(),
                "otio": str(otio_path.resolve()),
            }

        # Graceful fallback: import referenced clips into Media Pool bin and return manual import guidance
        self._ensure_bin(bin_name)
        media_paths = collect_otio_media_paths(otio_doc, otio_path.resolve().parent)
        imported_count = 0
        if media_paths:
            imported = self.media_pool.ImportMedia([str(p) for p in media_paths])
            imported_count = len(imported) if imported else 0

        return {
            "status": "fallback_media_pool_imported",
            "mode": "live",
            "bin": bin_name,
            "source_clips_found": len(media_paths),
            "source_clips_imported": imported_count,
            "guidance": (
                "Resolve's scripting ImportTimelineFromFile did not return a timeline for this .otio. "
                "Source clips have been imported into Media Pool bin "
                f"'{bin_name}'. Use File -> Import -> Timeline... (Ctrl+Shift+I / Cmd+Shift+I) "
                f"and select '{otio_path.resolve()}'."
            ),
        }

    def get_markers(self) -> dict[int, dict[str, Any]]:
        timeline = self._require_timeline()
        raw = timeline.GetMarkers() or {}
        return {int(k): v for k, v in raw.items()}


def get_session(mock: bool, mock_state: Path | None) -> MockResolveSession | LiveResolveSession:
    if mock:
        return MockResolveSession(mock_state)
    return LiveResolveSession()


def collect_otio_media_paths(otio_doc: dict[str, Any], otio_dir: Path) -> list[Path]:
    paths: list[Path] = []
    seen: set[Path] = set()
    tracks = ((otio_doc.get("tracks") or {}).get("children")) or []
    for track in tracks:
        for child in track.get("children") or []:
            if not str(child.get("OTIO_SCHEMA", "")).startswith("Clip"):
                continue
            refs = child.get("media_references") or {}
            active_key = child.get("active_media_reference_key", "DEFAULT_MEDIA")
            ref = refs.get(active_key) or {}
            if ref.get("OTIO_SCHEMA") != "ExternalReference.1":
                continue
            target = str(ref.get("target_url") or "")
            if not target:
                continue
            if target.startswith("file://"):
                parsed = urllib.parse.urlparse(target)
                raw_path = urllib.parse.unquote(parsed.path)
                if platform.system() == "Windows" and raw_path.startswith("/") and len(raw_path) > 2 and raw_path[2] == ":":
                    raw_path = raw_path[1:]
                p = Path(raw_path)
            else:
                p = (otio_dir / target).resolve()
            if p.exists() and p not in seen:
                seen.add(p)
                paths.append(p)
    return paths


def resolve_generation_mode(explicit_mode: str | None, images: list[Path], videos: list[Path]) -> str:
    if explicit_mode:
        return explicit_mode
    if videos or len(images) > 2:
        return "full-reference"
    if len(images) == 2:
        return "fl2va"
    if len(images) == 1:
        return "i2va"
    return "t2va"


def format_structured_prompt(raw_prompt: str, mode: str) -> str:
    """Wrap a concise editor prompt into a valid structured prompt if needed."""
    text = raw_prompt.strip()
    if mode == "full-reference":
        required = (
            "subject_definitions:",
            "summary:",
            "retention_analysis:",
            "detailed_description:",
            "overall_soundscape:",
            "non_diegetic_music:",
        )
        if all(sec in text for sec in required) and "[Shot 1]" in text:
            return text
        return (
            "subject_definitions:\n"
            "<Subject 1>: Primary subject and setting established from supplied reference media.\n\n"
            f"summary:\n{text}\n\n"
            "retention_analysis:\n"
            "Preserve identity, lighting, lens character, and framing continuity from supplied references.\n\n"
            f"detailed_description:\n[Shot 1] {text}\n\n"
            "overall_soundscape:\nNatural diegetic atmosphere matching the scene.\n\n"
            "non_diegetic_music:\nSubtle cinematic underscore supporting the pacing."
        )

    has_sections = (
        "integrated_multimodal_description:" in text
        and "overall_soundscape:" in text
        and "non_diegetic_music:" in text
        and "[Shot 1]" in text
    )
    if has_sections:
        return text

    prefix = ""
    if mode == "i2va" and "at 0.00 seconds into the target video" not in text:
        prefix = "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n\n"
    elif mode == "fl2va" and "aligns with the 0.00-second mark" not in text:
        prefix = (
            "For the target video, <Picture 1> aligns with the 0.00-second mark "
            "and <Picture 2> aligns with the final frame.\n\n"
        )

    return (
        f"{prefix}"
        f"integrated_multimodal_description: [Shot 1] {text}\n\n"
        "overall_soundscape: Natural diegetic atmosphere matching the scene.\n\n"
        "non_diegetic_music: Subtle cinematic underscore supporting the pacing."
    )


def build_playhead_manifest(
    prompt: str,
    duration: int,
    mode: str,
    images: list[Path],
    videos: list[Path],
    audios: list[Path],
    base_manifest_path: Path | None,
    fps: float,
    resolution_wh: tuple[int, int],
    model_override: str,
    playhead_frame: int,
) -> tuple[dict[str, Any], str]:
    defaults: dict[str, Any] = {
        "model": model_override or "minimax-h3",
        "resolution": "768p",
        "aspect_ratio": "16:9",
        "fps": int(round(fps)),
        "output_size": f"{resolution_wh[0]}x{resolution_wh[1]}",
        "gameplay_hud_enabled": False,
        "simulated_gameplay_badge": False,
    }
    project_name = "Resolve Playhead Generation"

    if base_manifest_path and base_manifest_path.exists():
        base_data = json.loads(base_manifest_path.read_text(encoding="utf-8"))
        base_defaults = base_data.get("defaults") or {}
        defaults.update(base_defaults)
        if model_override:
            defaults["model"] = model_override
        project_name = str(base_data.get("project") or project_name)

    assets: dict[str, str] = {}
    img_keys: list[str] = []
    for idx, img in enumerate(images, start=1):
        key = f"ref_img_{idx}"
        assets[key] = str(img.resolve())
        img_keys.append(key)

    vid_keys: list[str] = []
    for idx, vid in enumerate(videos, start=1):
        key = f"ref_vid_{idx}"
        assets[key] = str(vid.resolve())
        vid_keys.append(key)

    aud_keys: list[str] = []
    for idx, aud in enumerate(audios, start=1):
        key = f"ref_aud_{idx}"
        assets[key] = str(aud.resolve())
        aud_keys.append(key)

    shot_id = f"playhead_f{playhead_frame:06d}"
    shot: dict[str, Any] = {
        "id": shot_id,
        "act": 1,
        "title": f"Playhead Shot @ {frame_to_timecode(playhead_frame, fps)}",
        "category": "cinematic",
        "duration_sec": int(duration),
        "mode": mode,
        "hud": None,
        "prompt": format_structured_prompt(prompt, mode),
    }

    if mode == "i2va" and img_keys:
        shot["first_frame"] = img_keys[0]
    elif mode == "fl2va":
        if len(img_keys) >= 1:
            shot["first_frame"] = img_keys[0]
        if len(img_keys) >= 2:
            shot["last_frame"] = img_keys[1]
    elif mode == "full-reference":
        if img_keys:
            shot["first_frame"] = img_keys[0]
        if len(img_keys) > 1:
            shot["reference_images"] = img_keys[1:]
        if vid_keys:
            shot["reference_videos"] = vid_keys
        if aud_keys:
            shot["reference_audios"] = aud_keys

    manifest = {
        "project": project_name,
        "target_duration_sec": int(duration),
        "min_gameplay_ratio": 0.0,
        "defaults": defaults,
        "assets": assets,
        "shots": [shot],
    }
    return manifest, shot_id


def cmd_status(args: argparse.Namespace) -> int:
    session = get_session(args.mock, args.mock_state)
    status = session.get_status()
    print(json.dumps(status, indent=2))
    return 0


def cmd_generate_at_playhead(args: argparse.Namespace) -> int:
    session = get_session(args.mock, args.mock_state)
    status = session.get_status()
    fps = float(status["fps"])
    playhead_frame = int(status["playhead_frame"])
    width = int(status["width"])
    height = int(status["height"])

    images = [Path(p) for p in args.image]
    videos = [Path(p) for p in args.video]
    audios = [Path(p) for p in args.audio]
    mode = resolve_generation_mode(args.mode, images, videos)

    manifest_data, shot_id = build_playhead_manifest(
        prompt=args.prompt,
        duration=args.duration,
        mode=mode,
        images=images,
        videos=videos,
        audios=audios,
        base_manifest_path=args.manifest,
        fps=fps,
        resolution_wh=(width, height),
        model_override=args.model,
        playhead_frame=playhead_frame,
    )

    if args.manifest:
        work_dir = args.manifest.resolve().parent
        playhead_dir = work_dir / "renders" / "playhead"
        playhead_dir.mkdir(parents=True, exist_ok=True)
        temp_manifest = playhead_dir / f"{shot_id}_manifest.json"
        cleanup_dir: Path | None = None
    else:
        cleanup_dir = Path(tempfile.mkdtemp(prefix="open_cinema_playhead_"))
        work_dir = cleanup_dir
        temp_manifest = work_dir / f"{shot_id}_manifest.json"

    try:
        temp_manifest.write_text(json.dumps(manifest_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        cmd = [sys.executable, str(SCRIPTS_DIR / "render_pipeline.py"), str(temp_manifest), "--force"]
        if args.dry_run:
            cmd.append("--dry-run")
        if args.model:
            cmd.extend(["--model", args.model])

        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(
                f"render_pipeline.py exited with {proc.returncode}:\n{proc.stderr or proc.stdout}"
            )

        # Note: when --manifest is passed, temp_manifest lives under renders/playhead/,
        # and render_pipeline.py writes clips relative to temp_manifest.parent / renders / clips.
        # So read the clip from temp_manifest.parent / "renders" / "clips" / f"{shot_id}.mp4".
        rendered_clip = temp_manifest.parent / "renders" / "clips" / f"{shot_id}.mp4"
        model_used = str(manifest_data["defaults"].get("model", "minimax-h3"))
        marker_meta = {
            "shot_id": shot_id,
            "prompt": args.prompt,
            "mode": mode,
            "model": model_used,
            "seed": args.seed,
            "duration_sec": int(args.duration),
            "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
        marker_note = (
            f"Prompt: {args.prompt}\n"
            f"Mode: {mode} | Model: {model_used}"
            + (f" | Seed: {args.seed}" if args.seed is not None else "")
        )
        duration_frames = int(round(args.duration * fps))

        if args.dry_run:
            result = {
                "status": "dry_run",
                "mode": status["mode"],
                "project": status["project"],
                "timeline": status["timeline"],
                "playhead_frame": playhead_frame,
                "playhead_timecode": status["playhead_timecode"],
                "target_bin": args.bin,
                "target_track": args.track,
                "shot_id": shot_id,
                "generation_mode": mode,
                "model": model_used,
                "seed": args.seed,
                "expected_clip_path": str(rendered_clip),
                "clip_color": "Blue",
                "marker": marker_meta,
                "render_pipeline_output": proc.stdout.strip().splitlines(),
            }
            print(json.dumps(result, indent=2))
            return 0

        if not rendered_clip.exists():
            raise FileNotFoundError(f"Expected rendered clip was not created: {rendered_clip}")

        resolve_res = session.insert_generated_clip(
            media_path=rendered_clip,
            bin_name=args.bin,
            track_index=args.track,
            frame=playhead_frame,
            duration_frames=duration_frames,
            clip_color="Blue",
            marker_name=f"AI Gen: {shot_id}",
            marker_note=marker_note,
            marker_custom_data=json.dumps(marker_meta),
        )
        result = {
            "status": "inserted",
            "mode": status["mode"],
            "project": status["project"],
            "timeline": status["timeline"],
            "playhead_frame": playhead_frame,
            "playhead_timecode": status["playhead_timecode"],
            "bin": args.bin,
            "track": args.track,
            "shot_id": shot_id,
            "rendered_clip": str(rendered_clip),
            "marker": marker_meta,
            "resolve": resolve_res,
        }
        print(json.dumps(result, indent=2))
        return 0
    finally:
        if args.dry_run and cleanup_dir and cleanup_dir.exists():
            for child in cleanup_dir.rglob("*"):
                if child.is_file():
                    child.unlink(missing_ok=True)
            for child in sorted(cleanup_dir.rglob("*"), reverse=True):
                if child.is_dir():
                    child.rmdir()
            cleanup_dir.rmdir()


def cmd_import_otio(args: argparse.Namespace) -> int:
    otio_path = args.otio.resolve()
    if not otio_path.exists():
        raise FileNotFoundError(f"OTIO file not found: {otio_path}")
    otio_doc = json.loads(otio_path.read_text(encoding="utf-8"))
    session = get_session(args.mock, args.mock_state)
    res = session.import_otio(otio_doc, otio_path, args.bin, args.timeline_name)
    print(json.dumps(res, indent=2))
    return 0


def map_shots_to_frame_ranges(manifest: dict[str, Any], fps: float) -> list[tuple[int, int, str]]:
    ranges: list[tuple[int, int, str]] = []
    cursor = 0
    for shot in manifest.get("shots") or []:
        dur_frames = int(round(float(shot.get("duration_sec", 0)) * fps))
        ranges.append((cursor, cursor + dur_frames, str(shot.get("id", ""))))
        cursor += dur_frames
    return ranges


def match_marker_to_shot(
    frame: int,
    name: str,
    note: str,
    custom_data_obj: dict[str, Any] | None,
    shot_ranges: list[tuple[int, int, str]],
    valid_shot_ids: set[str],
) -> str | None:
    if custom_data_obj and custom_data_obj.get("shot_id") in valid_shot_ids:
        return str(custom_data_obj["shot_id"])
    for text in (name, note):
        for sid in sorted(valid_shot_ids, key=len, reverse=True):
            if re.search(rf"\b{re.escape(sid)}\b", text):
                return sid
    for start, end, sid in shot_ranges:
        if start <= frame < end:
            return sid
    return None


def cmd_sync_markers(args: argparse.Namespace) -> int:
    manifest_path = args.manifest.resolve()
    if not manifest_path.exists():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    session = get_session(args.mock, args.mock_state)
    status = session.get_status()
    fps = float((manifest.get("defaults") or {}).get("fps") or status["fps"] or 24.0)
    raw_markers = session.get_markers()

    shot_ranges = map_shots_to_frame_ranges(manifest, fps)
    valid_shot_ids = {str(s["id"]) for s in manifest.get("shots") or [] if "id" in s}

    synced: list[dict[str, Any]] = []
    by_shot: dict[str, list[dict[str, Any]]] = {}
    for frame in sorted(raw_markers):
        m = raw_markers[frame]
        color = str(m.get("color", "Blue"))
        category = MARKER_COLOR_CATEGORIES.get(color.lower(), "note")
        name = str(m.get("name", ""))
        note = str(m.get("note", ""))
        raw_custom = str(m.get("customData", "") or "")
        custom_obj: dict[str, Any] | None = None
        if raw_custom.strip().startswith("{"):
            try:
                custom_obj = json.loads(raw_custom)
            except json.JSONDecodeError:
                custom_obj = None

        shot_id = match_marker_to_shot(frame, name, note, custom_obj, shot_ranges, valid_shot_ids)
        entry = {
            "frame": frame,
            "timecode": frame_to_timecode(frame, fps),
            "color": color,
            "category": category,
            "shot_id": shot_id,
            "name": name,
            "note": note,
            "custom_data": custom_obj if custom_obj is not None else (raw_custom or None),
        }
        synced.append(entry)
        if shot_id:
            by_shot.setdefault(shot_id, []).append(entry)

    out_path = (args.output or (manifest_path.parent / "review_markers.json")).resolve()
    out_doc = {
        "project": status["project"],
        "timeline": status["timeline"],
        "manifest": str(manifest_path),
        "fps": fps,
        "synced_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "marker_count": len(synced),
        "markers": synced,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    shots_updated = 0
    if args.update_manifest:
        for shot in manifest.get("shots") or []:
            sid = str(shot.get("id", ""))
            entries = by_shot.get(sid)
            if not entries:
                continue
            cats = {e["category"] for e in entries}
            if "reshoot" in cats:
                shot["review_status"] = "reshoot"
            elif "revise" in cats:
                shot["review_status"] = "revise"
            elif "approved" in cats:
                shot["review_status"] = "approved"
            else:
                shot["review_status"] = "noted"
            shot["review_notes"] = [
                {
                    "timecode": e["timecode"],
                    "color": e["color"],
                    "category": e["category"],
                    "name": e["name"],
                    "note": e["note"],
                }
                for e in entries
            ]
            shots_updated += 1
        tmp = manifest_path.with_suffix(".tmp.json")
        tmp.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(manifest_path)

    summary = {
        "status": "synced",
        "mode": status["mode"],
        "output": str(out_path),
        "marker_count": len(synced),
        "matched_shots": len(by_shot),
        "manifest_updated": bool(args.update_manifest),
        "shots_updated": shots_updated,
    }
    print(json.dumps(summary, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="DaVinci Resolve Scripting API bridge for open-cinema-skills."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_status = sub.add_parser("status", help="Inspect active Resolve project, timeline, and playhead.")
    p_status.add_argument("--mock", action="store_true", help="Use deterministic simulated Resolve state.")
    p_status.add_argument("--mock-state", type=Path, default=None, help="Path to mock Resolve state JSON.")

    p_gen = sub.add_parser(
        "generate-at-playhead",
        help="Generate a video shot and insert it onto the active Resolve timeline at the playhead.",
    )
    p_gen.add_argument("--prompt", required=True, help="Shot generation prompt.")
    p_gen.add_argument("--duration", type=int, default=6, help="Clip duration in seconds (4..15, default: 6).")
    p_gen.add_argument(
        "--mode",
        choices=["t2va", "i2va", "fl2va", "full-reference"],
        default=None,
        help="Generation conditioning mode (auto-detected from --image/--video if omitted).",
    )
    p_gen.add_argument("--image", action="append", default=[], help="Reference/keyframe image path (repeatable).")
    p_gen.add_argument("--video", action="append", default=[], help="Reference video path (repeatable).")
    p_gen.add_argument("--audio", action="append", default=[], help="Reference audio path (repeatable).")
    p_gen.add_argument("--manifest", type=Path, default=None, help="Optional project manifest.json to inherit defaults from.")
    p_gen.add_argument("--bin", default="OpenCinema", help="Target Resolve Media Pool bin (default: OpenCinema).")
    p_gen.add_argument("--track", type=int, default=1, help="Target video track index (default: 1).")
    p_gen.add_argument("--model", default="", help="Override video model ID.")
    p_gen.add_argument("--seed", type=int, default=None, help="Optional seed recorded in clip marker metadata.")
    p_gen.add_argument("--dry-run", action="store_true", help="Validate and inspect without calling render API or mutating Resolve.")
    p_gen.add_argument("--mock", action="store_true", help="Use deterministic simulated Resolve state.")
    p_gen.add_argument("--mock-state", type=Path, default=None, help="Path to mock Resolve state JSON.")

    p_otio = sub.add_parser("import-otio", help="Import an OpenTimelineIO (.otio) timeline into Resolve.")
    p_otio.add_argument("--otio", type=Path, required=True, help="Path to .otio file.")
    p_otio.add_argument("--timeline-name", default=None, help="Override imported timeline name.")
    p_otio.add_argument("--bin", default="OpenCinema", help="Fallback Media Pool bin name.")
    p_otio.add_argument("--mock", action="store_true", help="Use deterministic simulated Resolve state.")
    p_otio.add_argument("--mock-state", type=Path, default=None, help="Path to mock Resolve state JSON.")

    p_sync = sub.add_parser(
        "sync-markers",
        help="Export Resolve timeline markers into review_markers.json and optionally update manifest.json.",
    )
    p_sync.add_argument("--manifest", type=Path, required=True, help="Path to project manifest.json.")
    p_sync.add_argument("--output", "-o", type=Path, default=None, help="Output review_markers.json path.")
    p_sync.add_argument(
        "--update-manifest",
        action="store_true",
        help="Write matched review_status and review_notes back into manifest.json.",
    )
    p_sync.add_argument("--mock", action="store_true", help="Use deterministic simulated Resolve state.")
    p_sync.add_argument("--mock-state", type=Path, default=None, help="Path to mock Resolve state JSON.")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.command == "status":
            return cmd_status(args)
        if args.command == "generate-at-playhead":
            return cmd_generate_at_playhead(args)
        if args.command == "import-otio":
            return cmd_import_otio(args)
        if args.command == "sync-markers":
            return cmd_sync_markers(args)
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
