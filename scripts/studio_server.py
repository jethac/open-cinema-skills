#!/usr/bin/env python3
"""Open Cinema Studio — local browser NLE, Storyboard Studio, and Editing Room server.

Stdlib-only Python 3.11+ server (`ThreadingHTTPServer`) serving `ui/studio/` and
exposing JSON REST + HTTP Range media streaming endpoints backed by the existing
open-cinema-skills scripts (`validate_manifest.py`, `render_pipeline.py`,
`export_otio.py`, `editing_room.py`).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.parse
import webbrowser
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
UI_DIR = REPO_ROOT / "ui" / "studio"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from validate_manifest import resolve_asset, validate_manifest  # noqa: E402

VALID_V2V_OPS = (
    "swap_person",
    "change_angle",
    "change_location",
    "move_camera",
    "relight",
    "inpaint",
    "upscale",
    "reframe",
)
COMFY_DEFAULT_OPS = {"relight", "inpaint", "upscale"}

DIALOGUE_RE = re.compile(r"<d>(?:\[[^\]]+\]\s*)?(.*?)</d>", re.DOTALL)
SHOT_TIME_RE = re.compile(r"\[Shot\s+(\d+)\]\s+At\s+(\d{2}):(\d{2}\.\d{3})")
SPEAKER_RE = re.compile(r"\((S\d+)\)")
LENS_RE = re.compile(r"\b(18|24|28|35|50|85|100|135)mm\b", re.IGNORECASE)

mimetypes.add_type("video/mp4", ".mp4")
mimetypes.add_type("image/jpeg", ".jpg")
mimetypes.add_type("image/jpeg", ".jpeg")
mimetypes.add_type("image/png", ".png")
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    return cleaned.strip("._") or "project"


def extract_dialogue_cues(shot: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract dialogue lines or title-card text with relative offset in seconds."""
    cues: list[dict[str, Any]] = []
    dur = float(shot.get("duration_sec") or 0)
    if shot.get("category") == "title_card":
        tc = shot.get("title_card") or {}
        headline = (tc.get("headline") or shot.get("title") or "").strip()
        if headline:
            cues.append(
                {
                    "speaker": "TITLE",
                    "text": headline,
                    "offset_sec": 0.4,
                    "duration_sec": max(1.5, dur - 0.8),
                    "kind": "title_card",
                }
            )
        return cues

    prompt = shot.get("prompt") or ""
    if not prompt:
        return cues

    # Map character positions of [Shot N] At MM:SS.mmm markers for cue timing.
    shot_marks: list[tuple[int, float]] = [(0, 0.5)]
    for m in SHOT_TIME_RE.finditer(prompt):
        t = int(m.group(2)) * 60.0 + float(m.group(3))
        shot_marks.append((m.start(), t))

    for idx, m in enumerate(DIALOGUE_RE.finditer(prompt)):
        text = " ".join(m.group(1).split())
        if not text:
            continue
        pos = m.start()
        base_t = 0.5
        for mark_pos, mark_t in shot_marks:
            if mark_pos <= pos:
                base_t = mark_t + 0.4
            else:
                break
        # Look backwards slightly for speaker tag (S1)/(S2)
        prefix = prompt[max(0, pos - 90) : pos]
        sp_matches = SPEAKER_RE.findall(prefix)
        speaker = sp_matches[-1] if sp_matches else f"S{idx + 1}"
        est_dur = min(max(1.8, len(text.split()) / 2.6), max(1.8, dur - base_t))
        cues.append(
            {
                "speaker": speaker,
                "text": text,
                "offset_sec": round(min(base_t, max(0.0, dur - 1.5)), 2),
                "duration_sec": round(est_dur, 2),
                "kind": "dialogue",
            }
        )
    return cues


def infer_studio_meta(shot: dict[str, Any]) -> dict[str, Any]:
    """Derive sensible default optics/emotion metadata when not yet saved on a shot."""
    existing = shot.get("studio")
    if isinstance(existing, dict):
        angle_raw = existing.get("angle") if isinstance(existing.get("angle"), dict) else {}
        return {
            "emotion": existing.get("emotion", "Tension"),
            "intensity": int(existing.get("intensity", 2)),
            "lens": existing.get("lens", "35mm"),
            "aperture": existing.get("aperture", "f/2.8"),
            "camera_move": existing.get("camera_move", "Dolly Push-In"),
            "tempo": existing.get("tempo", "Measured"),
            "notes": existing.get("notes", ""),
            "angle": {
                "azimuth": int(angle_raw.get("azimuth", 0)),
                "elevation": int(angle_raw.get("elevation", 10)),
                "zoom": float(angle_raw.get("zoom", 1.0)),
            },
        }

    prompt = (shot.get("prompt") or "").lower()
    cat = shot.get("category") or "cinematic"

    lens_match = LENS_RE.search(prompt)
    if lens_match:
        lens_val = f"{lens_match.group(1)}mm"
        if lens_val not in ("24mm", "35mm", "50mm", "85mm"):
            lens_val = "35mm"
    elif cat == "gameplay":
        lens_val = "35mm"
    elif cat == "title_card":
        lens_val = "50mm"
    else:
        lens_val = "50mm"

    if "isometric" in prompt:
        move = "Isometric Track"
        aperture = "f/8.0"
    elif "dolly" in prompt or "push-in" in prompt:
        move = "Dolly Push-In"
        aperture = "f/2.0"
    elif "handheld" in prompt:
        move = "Handheld"
        aperture = "f/2.8"
    elif "pedestal" in prompt or "crane" in prompt:
        move = "Pedestal / Crane"
        aperture = "f/4.0"
    elif "orbit" in prompt or "whip" in prompt:
        move = "Whip / Orbit"
        aperture = "f/2.8"
    else:
        move = "Static Lock"
        aperture = "f/2.8"

    if any(k in prompt for k in ("storm", "breach", "combat", "explosion", "sparks", "tactical")):
        emotion, intensity, tempo = "Urgency", 3, "Kinetic"
    elif any(k in prompt for k in ("dread", "foreclosure", "midnight", "burner", "extortion", "syndicate")):
        emotion, intensity, tempo = "Dread", 2, "Measured"
    elif any(k in prompt for k in ("warm", "porch", "smile", "tender", "coffee", "neighbour")):
        emotion, intensity, tempo = "Warmth", 2, "Contemplative"
    elif any(k in prompt for k in ("dawn", "mist", "peace", "river", "morning", "chores")):
        emotion, intensity, tempo = "Serenity", 1, "Contemplative"
    elif any(k in prompt for k in ("stealth", "silence", "cover", "spotlight")):
        emotion, intensity, tempo = "Tension", 3, "Driving"
    elif cat == "title_card":
        emotion, intensity, tempo = "Resolve", 2, "Measured"
    else:
        emotion, intensity, tempo = "Tension", 2, "Measured"

    return {
        "emotion": emotion,
        "intensity": intensity,
        "lens": lens_val,
        "aperture": aperture,
        "camera_move": move,
        "tempo": tempo,
        "notes": "",
        "angle": {"azimuth": 0, "elevation": 10, "zoom": 1.0},
    }


def extract_soundscape_snippet(prompt: str) -> str:
    if not prompt:
        return ""
    m = re.search(r"overall_soundscape:\s*(.+?)(?:\n\s*\n|non_diegetic_music:|$)", prompt, re.DOTALL | re.IGNORECASE)
    if m:
        return " ".join(m.group(1).split())
    return ""


def build_structured_prompt(
    raw_prompt: str,
    mode: str,
    duration_sec: int,
    camera_preset: str,
    has_first_frame: bool,
    has_extra_refs: bool,
) -> str:
    """Wrap a concise composer prompt into a valid H3 structured prompt if needed."""
    text = raw_prompt.strip()
    if not text:
        text = "Cinematic establishing shot with grounded natural lighting and continuous motion."
    if "integrated_multimodal_description:" in text or "detailed_description:" in text:
        return text

    cam_desc = {
        "35mm Push-In": "35mm anamorphic dolly push-in with small amplitude at slow speed",
        "50mm OTS": "Intimate 50mm over-the-shoulder static shot with shallow depth of field",
        "Isometric Lock 40°": "Continuous unbroken high elevated three-quarter isometric gameplay tracking shot with small amplitude at slow speed pitched down 40 degrees",
        "Handheld Tracking": "Tactile 35mm handheld tracking shot with small amplitude at slow speed",
        "Crane Pedestal": "Smooth pedestal up and tilt down with large amplitude at slow speed",
        "Static Wide": "Locked-off 24mm wide establishing composition with crisp deep focus",
    }.get(camera_preset, "35mm dolly push-in with small amplitude at slow speed")

    if mode == "full-reference":
        ref_line = "<Picture 1>: Primary visual style and subject reference plate." if (has_first_frame or has_extra_refs) else "<Subject 1>: Primary scene subject."
        return (
            f"subject_definitions:\n{ref_line}\n\n"
            f"summary:\n{duration_sec}s shot composed at playhead: {text}\n\n"
            "retention_analysis:\nPreserve lighting consistency, costume continuity, and grounded physical geometry throughout the clip.\n\n"
            f"detailed_description:\n[Shot 1] {cam_desc}. {text}\n\n"
            "overall_soundscape:\nGrounded diegetic room tone, natural atmospheric ambience, and crisp physical foley.\n\n"
            "non_diegetic_music:\nSubtle atmospheric underscore matching adjacent cuts."
        )

    prefix = ""
    if mode == "i2va":
        prefix = "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n\n"
    elif mode == "fl2va":
        prefix = "For the target video, <Picture 1> aligns with the 0.00-second mark and <Picture 2> aligns with the final frame.\n\n"

    return (
        f"{prefix}"
        f"integrated_multimodal_description: [Shot 1] {cam_desc}. {text}\n\n"
        "overall_soundscape: Grounded diegetic atmospheric ambience and natural physical foley.\n\n"
        "non_diegetic_music: Subtle cinema score bridging smoothly with neighboring timeline cuts."
    )


class StudioState:
    """Thread-safe state container for the active project and Editing Room session."""

    def __init__(self, manifest_path: Path, v2v_manifest_path: Path | None = None) -> None:
        self.manifest_path = manifest_path.resolve()
        self.manifest_dir = self.manifest_path.parent
        self.v2v_manifest_path = v2v_manifest_path.resolve() if v2v_manifest_path else None
        self.lock = threading.RLock()

        # Ephemeral thumbnail & mask caches in system temp — never pollute project folder.
        digest = hashlib.sha256(str(self.manifest_path).encode("utf-8")).hexdigest()[:12]
        self.thumb_cache_dir = Path(tempfile.gettempdir()) / "open_cinema_studio_thumbs" / digest
        self.thumb_cache_dir.mkdir(parents=True, exist_ok=True)
        self.mask_cache_dir = Path(tempfile.gettempdir()) / "open_cinema_studio_masks" / digest
        self.mask_cache_dir.mkdir(parents=True, exist_ok=True)
        self.has_ffmpeg = shutil.which("ffmpeg") is not None
        self.has_ffprobe = shutil.which("ffprobe") is not None
        self._qc_cache: dict[str, tuple[float, dict[str, Any]]] = {}

        self.v2v_session: dict[str, Any] = self._init_v2v_session()

    def load_manifest(self) -> dict[str, Any]:
        return json.loads(self.manifest_path.read_text(encoding="utf-8"))

    def resolve_clip_path(self, shot_id: str, prefer_staged: bool = True) -> tuple[Path | None, bool]:
        staged = self.manifest_dir / "renders" / "staged" / f"{shot_id}.mp4"
        raw = self.manifest_dir / "renders" / "clips" / f"{shot_id}.mp4"
        if prefer_staged and staged.is_file():
            return staged, True
        if raw.is_file():
            return raw, False
        if staged.is_file():
            return staged, True
        return None, False

    def find_master_video(self) -> Path | None:
        candidates = sorted(
            [p for p in self.manifest_dir.glob("*.mp4") if p.is_file()],
            key=lambda p: p.stat().st_size,
            reverse=True,
        )
        return candidates[0] if candidates else None

    def ensure_shot_thumbnail(self, shot_id: str, manifest: dict[str, Any]) -> Path | None:
        """Return a JPEG thumbnail path for a shot, extracting from MP4 into temp cache if needed."""
        cached = self.thumb_cache_dir / f"{safe_filename(shot_id)}.jpg"
        clip_path, _ = self.resolve_clip_path(shot_id, prefer_staged=True)

        if cached.is_file() and cached.stat().st_size > 1024:
            if clip_path is None or cached.stat().st_mtime >= clip_path.stat().st_mtime:
                return cached

        if clip_path is not None and self.has_ffmpeg:
            shot_obj = next((s for s in manifest.get("shots", []) if s.get("id") == shot_id), None)
            dur = float((shot_obj or {}).get("duration_sec") or 6.0)
            seek_sec = min(max(0.6, dur * 0.35), max(0.6, dur - 0.5))
            tmp_out = self.thumb_cache_dir / f"{safe_filename(shot_id)}.tmp.jpg"
            cmd = [
                "ffmpeg",
                "-y",
                "-ss",
                f"{seek_sec:.2f}",
                "-i",
                str(clip_path),
                "-vframes",
                "1",
                "-vf",
                "scale=480:-2",
                "-q:v",
                "4",
                str(tmp_out),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode == 0 and tmp_out.is_file() and tmp_out.stat().st_size > 512:
                tmp_out.replace(cached)
                return cached
            if tmp_out.exists():
                tmp_out.unlink(missing_ok=True)

        # Fallback to first_frame asset image
        shot_obj = next((s for s in manifest.get("shots", []) if s.get("id") == shot_id), None)
        if shot_obj:
            assets = manifest.get("assets") or {}
            ref_key = shot_obj.get("first_frame") or (
                (shot_obj.get("reference_images") or [None])[0]
            )
            if ref_key:
                p = resolve_asset(self.manifest_dir, assets, ref_key)
                if p.is_file():
                    return p
        return None

    def _init_v2v_session(self) -> dict[str, Any]:
        if self.v2v_manifest_path and self.v2v_manifest_path.is_file():
            data = json.loads(self.v2v_manifest_path.read_text(encoding="utf-8"))
            data.setdefault("mode", "session_file")
            data.setdefault("session_file", str(self.v2v_manifest_path))
            for s in data.get("shots", []):
                for layer in s.get("layers", []):
                    layer.setdefault("enabled", True)
                    layer.setdefault("params", {})
            return data

        # Build a non-destructive starter Editing Room session mapped from manifest shots.
        manifest = self.load_manifest()
        defaults = manifest.get("defaults") or {}
        fps = float(defaults.get("fps", 24))
        out_size = str(defaults.get("output_size", "1344x768"))
        try:
            w_s, h_s = out_size.lower().split("x", 1)
            width, height = int(w_s), int(h_s)
        except Exception:
            width, height = 1344, 768

        master = self.find_master_video()
        v2v_shots: list[dict[str, Any]] = []
        cursor = 0.0
        for idx, s in enumerate(manifest.get("shots", []), start=1):
            sid = str(s["id"])
            dur = float(s.get("duration_sec") or 0)
            clip_path, _ = self.resolve_clip_path(sid, prefer_staged=True)
            layers: list[dict[str, Any]] = []
            # Seed starter non-destructive layers on the opening cinematic shot so the Editing Room
            # immediately demonstrates stacked V2V workflow out of the box (never persisted unless saved).
            if idx == 1:
                layers = [
                    {
                        "layer_id": f"{sid}_L1",
                        "op": "relight",
                        "backend": "comfy",
                        "prompt": "Warm tungsten practical rim light from cabin interior window, cool overcast silver-blue dawn fill, soft atmospheric rain haze",
                        "ref": None,
                        "workflow": None,
                        "enabled": True,
                        "status": "pending",
                        "output": None,
                        "params": {"temperature": "5600K -> 4400K", "strength": 0.72},
                        "created_at": utc_now_iso(),
                    },
                    {
                        "layer_id": f"{sid}_L2",
                        "op": "move_camera",
                        "backend": "api",
                        "prompt": "Subtle 50mm dolly push-in with small amplitude at slow speed holding horizon lock on porch railing",
                        "ref": None,
                        "workflow": None,
                        "enabled": True,
                        "status": "pending",
                        "output": None,
                        "params": {"trajectory": "Slow Dolly Push-In", "amplitude": "small"},
                        "created_at": utc_now_iso(),
                    },
                    {
                        "layer_id": f"{sid}_L3",
                        "op": "upscale",
                        "backend": "comfy",
                        "prompt": "Upscale to 1080p temporal diffusion pass with LAB color lock and crisp cedar wood grain micro-detail",
                        "ref": None,
                        "workflow": None,
                        "enabled": True,
                        "status": "pending",
                        "output": None,
                        "params": {"target_resolution": "1080p", "color_lock": "LAB"},
                        "created_at": utc_now_iso(),
                    },
                ]

            v2v_shots.append(
                {
                    "id": sid,
                    "index": idx,
                    "title": s.get("title", sid),
                    "category": s.get("category", "cinematic"),
                    "start_sec": round(cursor, 3),
                    "end_sec": round(cursor + dur, 3),
                    "duration_sec": round(dur, 3),
                    "source_clip": str(clip_path) if clip_path else None,
                    "video_url": f"/media/clip/{urllib.parse.quote(sid)}.mp4" if clip_path else None,
                    "thumb_url": f"/media/thumb/{urllib.parse.quote(sid)}.jpg",
                    "layers": layers,
                }
            )
            cursor += dur

        return {
            "version": "1.0",
            "mode": "manifest_derived",
            "session_file": None,
            "created_at": utc_now_iso(),
            "source": {
                "path": str(master) if master else str(self.manifest_path),
                "duration_sec": round(cursor, 3),
                "width": width,
                "height": height,
                "fps": fps,
                "has_audio": True,
            },
            "shots": v2v_shots,
        }

    def persist_v2v_if_backed(self) -> None:
        if self.v2v_manifest_path and self.v2v_session.get("mode") == "session_file":
            tmp = self.v2v_manifest_path.with_suffix(".tmp.json")
            tmp.write_text(json.dumps(self.v2v_session, indent=2) + "\n", encoding="utf-8")
            tmp.replace(self.v2v_manifest_path)

    def enriched_v2v_session(self) -> dict[str, Any]:
        session = json.loads(json.dumps(self.v2v_session))
        if session.get("mode") == "session_file" and self.v2v_manifest_path:
            for s in session.get("shots", []):
                if s.get("source_clip") and not s.get("video_url"):
                    s["video_url"] = "/media/v2v/" + urllib.parse.quote(s["source_clip"], safe="/")
                if s.get("thumb") and not s.get("thumb_url"):
                    s["thumb_url"] = "/media/v2v/" + urllib.parse.quote(s["thumb"], safe="/")
                for layer in s.get("layers", []):
                    if layer.get("output"):
                        layer["output_url"] = "/media/v2v/" + urllib.parse.quote(layer["output"], safe="/")
        return session

    def get_project_payload(self) -> dict[str, Any]:
        with self.lock:
            manifest = self.load_manifest()
            ok, validation = validate_manifest(self.manifest_path, check_files=True)
            defaults = manifest.get("defaults") or {}
            fps = float(defaults.get("fps", 24))
            assets_raw: dict[str, str] = manifest.get("assets") or {}

            assets_info: dict[str, dict[str, Any]] = {}
            for key, raw_path in assets_raw.items():
                resolved = resolve_asset(self.manifest_dir, assets_raw, key)
                exists = resolved.is_file()
                assets_info[key] = {
                    "key": key,
                    "path": raw_path,
                    "filename": resolved.name,
                    "exists": exists,
                    "url": f"/media/asset/{urllib.parse.quote(key)}" if exists else None,
                }

            shots_enriched: list[dict[str, Any]] = []
            cursor = 0.0
            rendered_count = 0
            staged_count = 0

            for idx, shot in enumerate(manifest.get("shots") or []):
                sid = str(shot.get("id") or f"s{idx + 1:02d}")
                dur = float(shot.get("duration_sec") or 0)
                clip_path, is_staged = self.resolve_clip_path(sid, prefer_staged=True)
                raw_path, _ = self.resolve_clip_path(sid, prefer_staged=False)
                has_video = clip_path is not None
                if has_video:
                    rendered_count += 1
                if is_staged:
                    staged_count += 1

                ff_key = shot.get("first_frame")
                ff_url = assets_info[ff_key]["url"] if (ff_key and ff_key in assets_info) else None
                ref_list = []
                for rkey in shot.get("reference_images") or []:
                    if rkey in assets_info:
                        ref_list.append(assets_info[rkey])
                    else:
                        ref_list.append({"key": rkey, "filename": rkey, "exists": False, "url": None})

                thumb_url: str | None = None
                if has_video:
                    thumb_url = f"/media/thumb/{urllib.parse.quote(sid)}.jpg"
                elif ff_url:
                    thumb_url = ff_url
                elif ref_list and ref_list[0].get("url"):
                    thumb_url = ref_list[0]["url"]

                cues = extract_dialogue_cues(shot)
                studio_meta = infer_studio_meta(shot)
                soundscape = extract_soundscape_snippet(shot.get("prompt") or "")

                shots_enriched.append(
                    {
                        "id": sid,
                        "index": idx,
                        "start_sec": round(cursor, 3),
                        "end_sec": round(cursor + dur, 3),
                        "duration_sec": dur,
                        "rendered": has_video,
                        "staged": is_staged,
                        "video_url": f"/media/clip/{urllib.parse.quote(sid)}.mp4" if has_video else None,
                        "raw_video_url": f"/media/raw/{urllib.parse.quote(sid)}.mp4" if raw_path else None,
                        "thumb_url": thumb_url,
                        "first_frame_url": ff_url,
                        "references": ref_list,
                        "cues": cues,
                        "has_dialogue": any(c["kind"] == "dialogue" for c in cues),
                        "soundscape": soundscape,
                        "studio": studio_meta,
                    }
                )
                cursor += dur

            master = self.find_master_video()
            master_info = (
                {
                    "filename": master.name,
                    "url": f"/media/master/{urllib.parse.quote(master.name)}",
                    "size_mb": round(master.stat().st_size / (1024 * 1024), 2),
                }
                if master
                else None
            )

            total_dur = validation.get("total_duration_sec", int(round(cursor)))
            metrics = {
                "project": manifest.get("project", self.manifest_path.stem),
                "total_shots": len(manifest.get("shots") or []),
                "rendered_count": rendered_count,
                "staged_count": staged_count,
                "total_duration_sec": total_dur,
                "target_duration_sec": manifest.get("target_duration_sec"),
                "gameplay_sec": validation.get("gameplay_sec", 0),
                "cinematic_sec": validation.get("cinematic_sec", 0),
                "title_card_sec": validation.get("title_card_sec", 0),
                "gameplay_ratio": validation.get("gameplay_ratio", 0.0),
                "min_gameplay_ratio": float(manifest.get("min_gameplay_ratio", 0.0)),
                "fps": fps,
                "resolution": defaults.get("resolution", "768p"),
                "output_size": defaults.get("output_size", "1344x768"),
                "aspect_ratio": defaults.get("aspect_ratio", "16:9"),
                "api_configured": bool(os.environ.get("VIDEO_API_BASE_URL") and os.environ.get("VIDEO_API_KEY")),
            }

            return {
                "manifest_name": self.manifest_path.name,
                "manifest": manifest,
                "shots_meta": shots_enriched,
                "assets": assets_info,
                "master_video": master_info,
                "metrics": metrics,
                "validation": {
                    "ok": ok,
                    "errors": validation.get("errors", []),
                    "warnings": validation.get("warnings", []),
                    "acts": validation.get("acts", {}),
                },
                "v2v_manifest": self.enriched_v2v_session(),
            }

    def save_manifest(self, new_manifest: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            if not isinstance(new_manifest, dict) or not isinstance(new_manifest.get("shots"), list):
                raise ValueError("Manifest payload must be a JSON object with a 'shots' list.")

            # Validate using a temporary file in the manifest directory so relative assets resolve identically.
            tmp_validate = self.manifest_dir / f".studio_validate_{os.getpid()}.tmp.json"
            try:
                tmp_validate.write_text(json.dumps(new_manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                ok, summary = validate_manifest(tmp_validate, check_files=True)
            finally:
                tmp_validate.unlink(missing_ok=True)

            backup_path = self.manifest_path.with_suffix(".json.bak")
            if self.manifest_path.is_file():
                shutil.copy2(self.manifest_path, backup_path)

            tmp_save = self.manifest_path.with_suffix(".studio_save.tmp.json")
            tmp_save.write_text(json.dumps(new_manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            tmp_save.replace(self.manifest_path)

            return {
                "ok": True,
                "valid": ok,
                "backup": backup_path.name,
                "validation": {
                    "ok": ok,
                    "errors": summary.get("errors", []),
                    "warnings": summary.get("warnings", []),
                },
            }

    def generate_at_playhead(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            manifest = self.load_manifest()
            existing_ids = {str(s.get("id")) for s in manifest.get("shots") or []}
            shot_id = str(payload.get("shot_id") or "").strip()
            if not shot_id:
                idx = len(existing_ids) + 1
                while f"s{idx:02d}" in existing_ids:
                    idx += 1
                shot_id = f"s{idx:02d}"

            kind = str(payload.get("kind") or payload.get("category") or "cinematic").strip()
            if kind not in ("gameplay", "cinematic", "title_card"):
                kind = "cinematic"

            mode = str(payload.get("mode") or ("local" if kind == "title_card" else "i2va")).strip()
            duration = int(payload.get("duration") or payload.get("duration_sec") or 8)
            duration = max(2, min(15, duration)) if kind == "title_card" else max(4, min(15, duration))
            act = int(payload.get("act") or 1)
            title = str(payload.get("title") or f"Composed Beat {shot_id}").strip()
            camera_preset = str(payload.get("camera_preset") or "35mm Push-In").strip()
            ref_assets = [str(r) for r in (payload.get("reference_assets") or []) if r]
            first_frame = payload.get("first_frame") or (ref_assets[0] if ref_assets else None)
            extra_refs = [r for r in ref_assets if r != first_frame]

            if kind != "title_card" and not first_frame and mode in ("i2va", "fl2va"):
                mode = "t2va"

            raw_prompt = str(payload.get("prompt") or "").strip()
            if kind == "title_card":
                new_shot: dict[str, Any] = {
                    "id": shot_id,
                    "act": act,
                    "title": title,
                    "category": "title_card",
                    "duration_sec": duration,
                    "mode": "local",
                    "title_card": {
                        "kicker": str(payload.get("kicker") or f"ACT {act}").upper(),
                        "headline": raw_prompt or title.upper(),
                        "subtitle": str(payload.get("subtitle") or "OPEN CINEMA STUDIO"),
                        "bg_color": "0x0B0D11",
                    },
                }
            else:
                structured_prompt = build_structured_prompt(
                    raw_prompt=raw_prompt,
                    mode=mode,
                    duration_sec=duration,
                    camera_preset=camera_preset,
                    has_first_frame=bool(first_frame),
                    has_extra_refs=bool(extra_refs),
                )
                new_shot = {
                    "id": shot_id,
                    "act": act,
                    "title": title,
                    "category": kind,
                    "duration_sec": duration,
                    "mode": mode,
                    "hud": None,
                    "prompt": structured_prompt,
                }
                if first_frame:
                    new_shot["first_frame"] = first_frame
                if extra_refs:
                    new_shot["reference_images"] = extra_refs

            backend_route = str(payload.get("backend_route") or "cloud").strip().lower()
            if backend_route not in ("cloud", "local"):
                backend_route = "cloud"

            api_ready = bool(os.environ.get("VIDEO_API_BASE_URL") and os.environ.get("VIDEO_API_KEY"))
            requested_dry = bool(payload.get("dry_run", True))
            effective_dry_run = requested_dry or (backend_route == "local") or (not api_ready)
            fallback_note = ""
            if backend_route == "local":
                fallback_note = "Routed to Local GPU (ComfyUI / Unified Memory · $0.00 compute) — validated shot manifest via dry-run."
            elif not requested_dry and not api_ready:
                fallback_note = "VIDEO_API_BASE_URL / VIDEO_API_KEY not set — ran safe --dry-run verification."

            if kind == "title_card":
                return {
                    "ok": True,
                    "status": "composed_local_title_card",
                    "dry_run": True,
                    "note": "Local title card composed; click Save to persist manifest.",
                    "shot": new_shot,
                    "insert_after": payload.get("insert_after"),
                    "command": "local title_card (no video API call required)",
                    "stdout": f"[LOCAL {shot_id}] Title card '{new_shot['title_card']['headline']}' ({duration}s) ready.",
                    "stderr": "",
                    "returncode": 0,
                }

            # Build isolated single-shot manifest pointing to resolved absolute assets so
            # we never mutate the user's manifest on disk during Ctrl+J composition.
            abs_assets: dict[str, str] = {}
            manifest_assets = manifest.get("assets") or {}
            for k, v in manifest_assets.items():
                abs_assets[k] = str(resolve_asset(self.manifest_dir, manifest_assets, k))

            temp_manifest = {
                "project": manifest.get("project", "studio_compose"),
                "defaults": manifest.get("defaults") or {"aspect_ratio": "16:9", "resolution": "768p", "fps": 24},
                "assets": abs_assets,
                "shots": [new_shot],
            }

            with tempfile.TemporaryDirectory(prefix="cinema_studio_gen_") as tmp_dir_str:
                tmp_manifest_path = Path(tmp_dir_str) / "manifest.json"
                tmp_manifest_path.write_text(json.dumps(temp_manifest, indent=2), encoding="utf-8")
                cmd = [
                    sys.executable,
                    str(SCRIPTS_DIR / "render_pipeline.py"),
                    str(tmp_manifest_path),
                    "--shots",
                    shot_id,
                ]
                if effective_dry_run:
                    cmd.append("--dry-run")

                proc = subprocess.run(cmd, capture_output=True, text=True)

                # If live render succeeded, copy rendered clip into project's renders/clips/
                if not effective_dry_run and proc.returncode == 0:
                    rendered = Path(tmp_dir_str) / "renders" / "clips" / f"{shot_id}.mp4"
                    if rendered.is_file():
                        dest = self.manifest_dir / "renders" / "clips" / f"{shot_id}.mp4"
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(rendered, dest)

            return {
                "ok": proc.returncode == 0,
                "status": "dry_run_ok" if (effective_dry_run and proc.returncode == 0) else ("rendered" if proc.returncode == 0 else "error"),
                "dry_run": effective_dry_run,
                "backend_route": backend_route,
                "note": fallback_note,
                "shot": new_shot,
                "insert_after": payload.get("insert_after"),
                "command": " ".join(
                    [
                        "python",
                        "scripts/render_pipeline.py",
                        "<temp_manifest.json>",
                        "--shots",
                        shot_id,
                        *(["--dry-run"] if effective_dry_run else []),
                    ]
                ),
                "stdout": proc.stdout.strip(),
                "stderr": proc.stderr.strip(),
                "returncode": proc.returncode,
            }

    def export_otio_action(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            manifest = self.load_manifest()
            default_name = f"{safe_filename(manifest.get('project') or self.manifest_path.stem)}.otio"
            req_out = str(payload.get("output_path") or "").strip()
            if req_out:
                out_path = Path(req_out)
                if not out_path.is_absolute():
                    out_path = (self.manifest_dir / out_path).resolve()
            else:
                out_path = (self.manifest_dir / default_name).resolve()

            cmd = [
                sys.executable,
                str(SCRIPTS_DIR / "export_otio.py"),
                str(self.manifest_path),
                "--output",
                str(out_path),
            ]
            if payload.get("no_missing_error", True):
                cmd.append("--no-missing-error")
            if payload.get("absolute_paths", False):
                cmd.append("--absolute-paths")

            proc = subprocess.run(cmd, capture_output=True, text=True)
            summary: dict[str, Any] = {
                "ok": proc.returncode == 0,
                "output_path": str(out_path),
                "filename": out_path.name,
                "stdout": proc.stdout.strip(),
                "stderr": proc.stderr.strip(),
                "returncode": proc.returncode,
            }
            if proc.returncode == 0 and out_path.is_file():
                doc = json.loads(out_path.read_text(encoding="utf-8"))
                v1_children = doc.get("tracks", {}).get("children", [{}])[0].get("children", [])
                missing = sum(
                    1
                    for c in v1_children
                    if (c.get("media_references", {}).get("DEFAULT_MEDIA", {}).get("OTIO_SCHEMA") == "MissingReference.1")
                )
                summary["clip_count"] = len(v1_children)
                summary["missing_count"] = missing
                summary["size_kb"] = round(out_path.stat().st_size / 1024, 1)
            return summary

    def export_nle_action(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Export the active project manifest to OTIO, FCPXML, FCP7 XML, Kdenlive, or DaVinci Resolve."""
        with self.lock:
            fmt = str(payload.get("format") or "otio").strip().lower()
            valid_formats = ("otio", "fcpxml", "fcp7xml", "kdenlive", "resolve-import")
            if fmt not in valid_formats:
                raise ValueError(f"Unsupported NLE export format '{fmt}'. Valid: {', '.join(valid_formats)}")

            if fmt == "otio":
                res = self.export_otio_action(payload)
                res["format"] = "otio"
                return res

            manifest = self.load_manifest()
            stem = safe_filename(manifest.get("project") or self.manifest_path.stem)
            shot_count = len(manifest.get("shots") or [])

            def resolve_out(ext: str) -> Path:
                req_out = str(payload.get("output_path") or "").strip()
                if req_out:
                    p = Path(req_out)
                    return p if p.is_absolute() else (self.manifest_dir / p).resolve()
                return (self.manifest_dir / f"{stem}{ext}").resolve()

            if fmt in ("fcpxml", "fcp7xml"):
                ext = ".fcpxml" if fmt == "fcpxml" else ".xml"
                out_path = resolve_out(ext)
                cmd = [
                    sys.executable,
                    str(SCRIPTS_DIR / "export_otio.py"),
                    str(self.manifest_path),
                    "--output",
                    str(out_path),
                    "--format",
                    fmt,
                ]
                if payload.get("no_missing_error", True):
                    cmd.append("--no-missing-error")
                if payload.get("absolute_paths", False):
                    cmd.append("--absolute-paths")

                proc = subprocess.run(cmd, capture_output=True, text=True)
                summary: dict[str, Any] = {
                    "ok": proc.returncode == 0,
                    "format": fmt,
                    "output_path": str(out_path),
                    "filename": out_path.name,
                    "clip_count": shot_count,
                    "stdout": proc.stdout.strip(),
                    "stderr": proc.stderr.strip(),
                    "returncode": proc.returncode,
                }
                if proc.returncode == 0 and out_path.is_file():
                    summary["size_kb"] = round(out_path.stat().st_size / 1024, 1)
                return summary

            if fmt == "kdenlive":
                out_path = resolve_out(".kdenlive")
                cmd = [
                    sys.executable,
                    str(SCRIPTS_DIR / "kdenlive_bridge.py"),
                    "--manifest",
                    str(self.manifest_path),
                    "--output",
                    str(out_path),
                ]
                if payload.get("absolute_paths", False):
                    cmd.append("--absolute-paths")

                proc = subprocess.run(cmd, capture_output=True, text=True)
                summary = {
                    "ok": proc.returncode == 0,
                    "format": "kdenlive",
                    "output_path": str(out_path),
                    "filename": out_path.name,
                    "clip_count": shot_count,
                    "stdout": proc.stdout.strip(),
                    "stderr": proc.stderr.strip(),
                    "returncode": proc.returncode,
                }
                if proc.returncode == 0 and out_path.is_file():
                    summary["size_kb"] = round(out_path.stat().st_size / 1024, 1)
                    try:
                        parsed = json.loads(proc.stdout)
                        summary["clip_count"] = int(parsed.get("shots", shot_count))
                        summary["guides"] = int(parsed.get("guides", 0))
                    except Exception:
                        pass
                return summary

            # fmt == "resolve-import"
            otio_res = self.export_otio_action({**payload, "output_path": ""})
            if not otio_res.get("ok"):
                otio_res["format"] = "resolve-import"
                return otio_res

            otio_path = Path(otio_res["output_path"])
            use_mock = bool(payload.get("mock", False))
            base_cmd = [
                sys.executable,
                str(SCRIPTS_DIR / "resolve_bridge.py"),
                "import-otio",
                "--otio",
                str(otio_path),
                "--timeline-name",
                str(manifest.get("project") or stem),
            ]
            if use_mock:
                base_cmd.append("--mock")

            proc = subprocess.run(base_cmd, capture_output=True, text=True)
            fallback_mock = False
            note = ""
            if proc.returncode != 0 and not use_mock:
                # Gracefully fall back to deterministic --mock verification with user instructions
                mock_cmd = [*base_cmd, "--mock"]
                mock_proc = subprocess.run(mock_cmd, capture_output=True, text=True)
                fallback_mock = True
                note = (
                    f"DaVinci Resolve is not open locally — exported {otio_path.name} and verified import via --mock. "
                    f"In Resolve, use File > Import > Timeline to open {otio_path.name}."
                )
                return {
                    "ok": mock_proc.returncode == 0,
                    "format": "resolve-import",
                    "fallback_mock": fallback_mock,
                    "note": note,
                    "output_path": str(otio_path),
                    "filename": otio_path.name,
                    "clip_count": otio_res.get("clip_count", shot_count),
                    "size_kb": otio_res.get("size_kb", 0),
                    "stdout": mock_proc.stdout.strip(),
                    "stderr": proc.stderr.strip(),
                    "returncode": mock_proc.returncode,
                }

            return {
                "ok": proc.returncode == 0,
                "format": "resolve-import",
                "fallback_mock": use_mock,
                "note": note or f"Imported {otio_path.name} into DaVinci Resolve.",
                "output_path": str(otio_path),
                "filename": otio_path.name,
                "clip_count": otio_res.get("clip_count", shot_count),
                "size_kb": otio_res.get("size_kb", 0),
                "stdout": proc.stdout.strip(),
                "stderr": proc.stderr.strip(),
                "returncode": proc.returncode,
            }

    def get_shot_qc(self, shot_id: str) -> dict[str, Any]:
        """Return lightweight ffprobe QC telemetry for a shot clip (mtime-cached)."""
        with self.lock:
            manifest = self.load_manifest()
            shot = next((s for s in (manifest.get("shots") or []) if str(s.get("id")) == shot_id), None)
            if shot is None:
                raise KeyError(f"Shot '{shot_id}' not found in manifest.")

            clip_path, is_staged = self.resolve_clip_path(shot_id, prefer_staged=True)
            defaults = manifest.get("defaults") or {}
            out_size = str(defaults.get("output_size", "1344x768"))
            try:
                dw, dh = (int(x) for x in out_size.lower().split("x", 1))
            except Exception:
                dw, dh = 1344, 768

            base_info: dict[str, Any] = {
                "ok": True,
                "shot_id": shot_id,
                "exists": clip_path is not None,
                "staged": is_staged,
                "filename": clip_path.name if clip_path else None,
                "file_size_mb": round(clip_path.stat().st_size / (1024 * 1024), 2) if clip_path else 0.0,
                "expected_duration_sec": float(shot.get("duration_sec") or 0),
                "actual_duration_sec": None,
                "width": dw,
                "height": dh,
                "fps": float(defaults.get("fps", 24)),
                "video_codec": None,
                "has_audio": shot.get("category") != "title_card",
                "audio_codec": None,
                "sample_rate": 48000 if shot.get("category") != "title_card" else None,
                "channels": 2 if shot.get("category") != "title_card" else 0,
                "probed": False,
            }
            if clip_path is None or not self.has_ffprobe:
                return base_info

            mtime = clip_path.stat().st_mtime
            cache_key = str(clip_path)
            cached = self._qc_cache.get(cache_key)
            if cached and cached[0] == mtime:
                merged = {**base_info, **cached[1]}
                merged["expected_duration_sec"] = base_info["expected_duration_sec"]
                return merged

            proc = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-show_format",
                    "-show_streams",
                    "-of",
                    "json",
                    str(clip_path),
                ],
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                return base_info

            try:
                info = json.loads(proc.stdout)
                streams = info.get("streams") or []
                fmt_info = info.get("format") or {}
                v_st = next((s for s in streams if s.get("codec_type") == "video"), None)
                a_st = next((s for s in streams if s.get("codec_type") == "audio"), None)
                probed_patch: dict[str, Any] = {"probed": True}
                dur_raw = fmt_info.get("duration") or (v_st.get("duration") if v_st else None)
                if dur_raw is not None:
                    probed_patch["actual_duration_sec"] = round(float(dur_raw), 2)
                if v_st:
                    probed_patch["width"] = int(v_st.get("width") or dw)
                    probed_patch["height"] = int(v_st.get("height") or dh)
                    probed_patch["video_codec"] = str(v_st.get("codec_name") or "h264")
                    rate_str = str(v_st.get("avg_frame_rate") or v_st.get("r_frame_rate") or "")
                    if "/" in rate_str:
                        n_s, d_s = rate_str.split("/", 1)
                        if float(d_s) > 0 and float(n_s) > 0:
                            probed_patch["fps"] = round(float(n_s) / float(d_s), 2)
                if a_st:
                    probed_patch["has_audio"] = True
                    probed_patch["audio_codec"] = str(a_st.get("codec_name") or "aac")
                    probed_patch["sample_rate"] = int(a_st.get("sample_rate") or 48000)
                    probed_patch["channels"] = int(a_st.get("channels") or 2)
                else:
                    probed_patch["has_audio"] = False
                    probed_patch["audio_codec"] = None
                    probed_patch["sample_rate"] = None
                    probed_patch["channels"] = 0
                self._qc_cache[cache_key] = (mtime, probed_patch)
                return {**base_info, **probed_patch}
            except Exception:
                return base_info

    def editing_room_mask(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Save drawn mask PNG + SAM2 point metadata and attach/update an inpaint V2V layer."""
        with self.lock:
            shot_id = str(payload.get("shot_id") or "").strip()
            shots = self.v2v_session.get("shots") or []
            shot = next((s for s in shots if s.get("id") == shot_id), None)
            if shot is None:
                raise KeyError(f"Shot '{shot_id}' not found in Editing Room session.")

            source = self.v2v_session.get("source") or {}
            width = max(64, int(payload.get("width") or source.get("width") or 1344))
            height = max(64, int(payload.get("height") or source.get("height") or 768))

            def clean_points(raw: Any) -> list[dict[str, int]]:
                out: list[dict[str, int]] = []
                if isinstance(raw, list):
                    for pt in raw:
                        if isinstance(pt, dict) and "x" in pt and "y" in pt:
                            out.append(
                                {
                                    "x": max(0, min(width, int(round(float(pt["x"]))))),
                                    "y": max(0, min(height, int(round(float(pt["y"]))))),
                                }
                            )
                return out

            pos_pts = clean_points(payload.get("positive_points"))
            neg_pts = clean_points(payload.get("negative_points"))

            if self.v2v_manifest_path and self.v2v_session.get("mode") == "session_file":
                mask_dir = self.v2v_manifest_path.parent / "masks"
            else:
                mask_dir = self.mask_cache_dir
            mask_dir.mkdir(parents=True, exist_ok=True)

            safe_id = safe_filename(shot_id)
            mask_png_path = mask_dir / f"mask_{safe_id}.png"
            mask_json_path = mask_dir / f"mask_{safe_id}.json"

            mask_b64 = str(payload.get("mask_png_b64") or "").strip()
            if mask_b64:
                if "," in mask_b64 and mask_b64.startswith("data:"):
                    mask_b64 = mask_b64.split(",", 1)[1]
                png_bytes = base64.b64decode(mask_b64)
                mask_png_path.write_bytes(png_bytes)

            prompt_text = str(payload.get("prompt") or "").strip()
            if not prompt_text:
                prompt_text = (
                    f"Remove masked region cleanly with SAM2 + ProPainter temporal fill "
                    f"({len(pos_pts)}+ / {len(neg_pts)}- points, {width}x{height})"
                )

            workflow_rel = "skills/comfy-postprod/workflows/video_inpaint_remove.json"
            mask_meta = {
                "shot_id": shot_id,
                "width": width,
                "height": height,
                "workflow": workflow_rel,
                "mask_png": str(mask_png_path),
                "coordinates_positive": pos_pts,
                "coordinates_negative": neg_pts,
                "coordinates_positive_json": json.dumps(pos_pts),
                "coordinates_negative_json": json.dumps(neg_pts),
                "prompt": prompt_text,
                "updated_at": utc_now_iso(),
            }
            mask_json_path.write_text(json.dumps(mask_meta, indent=2) + "\n", encoding="utf-8")

            layers: list[dict[str, Any]] = shot.setdefault("layers", [])
            req_layer_id = str(payload.get("layer_id") or "").strip()
            target_layer = None
            if req_layer_id:
                target_layer = next((l for l in layers if l.get("layer_id") == req_layer_id), None)
            if target_layer is None:
                target_layer = next(
                    (l for l in reversed(layers) if l.get("op") == "inpaint"),
                    None,
                )

            mask_url = f"/media/mask/{urllib.parse.quote(mask_png_path.name)}"
            layer_params = {
                "workflow_template": "video_inpaint_remove.json",
                "mask_png": str(mask_png_path),
                "mask_json": str(mask_json_path),
                "mask_url": mask_url,
                "width": width,
                "height": height,
                "coordinates_positive": pos_pts,
                "coordinates_negative": neg_pts,
            }

            if target_layer is not None:
                target_layer["op"] = "inpaint"
                target_layer["backend"] = "comfy"
                target_layer["workflow"] = workflow_rel
                target_layer["prompt"] = prompt_text
                target_layer["enabled"] = True
                target_layer["status"] = "pending"
                target_layer["params"] = {**(target_layer.get("params") or {}), **layer_params}
                layer_id = str(target_layer["layer_id"])
            else:
                next_num = len(layers) + 1
                existing_lids = {l.get("layer_id") for l in layers}
                while f"{shot_id}_L{next_num}" in existing_lids:
                    next_num += 1
                layer_id = f"{shot_id}_L{next_num}"
                layers.append(
                    {
                        "layer_id": layer_id,
                        "op": "inpaint",
                        "backend": "comfy",
                        "prompt": prompt_text,
                        "ref": None,
                        "workflow": workflow_rel,
                        "enabled": True,
                        "status": "pending",
                        "output": None,
                        "params": layer_params,
                        "created_at": utc_now_iso(),
                    }
                )

            self.persist_v2v_if_backed()
            return {
                "ok": True,
                "shot_id": shot_id,
                "layer_id": layer_id,
                "mask_png": str(mask_png_path),
                "mask_json": str(mask_json_path),
                "mask_url": mask_url,
                "workflow": workflow_rel,
                "coordinates_positive": pos_pts,
                "coordinates_negative": neg_pts,
                "v2v_manifest": self.enriched_v2v_session(),
            }

    def editing_room_layer(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            action = str(payload.get("action") or "add").strip()
            shot_id = str(payload.get("shot_id") or "").strip()
            shots = self.v2v_session.get("shots") or []
            shot = next((s for s in shots if s.get("id") == shot_id), None)
            if shot is None:
                raise KeyError(f"Shot '{shot_id}' not found in Editing Room session.")

            layers: list[dict[str, Any]] = shot.setdefault("layers", [])

            if action == "add":
                op = str(payload.get("op") or "relight").strip()
                if op not in VALID_V2V_OPS:
                    raise ValueError(f"Unsupported V2V op '{op}'. Valid: {', '.join(VALID_V2V_OPS)}")
                backend = str(payload.get("backend") or ("comfy" if op in COMFY_DEFAULT_OPS else "api")).strip()
                if backend not in ("api", "comfy"):
                    backend = "api"
                next_num = len(layers) + 1
                existing_lids = {l.get("layer_id") for l in layers}
                while f"{shot_id}_L{next_num}" in existing_lids:
                    next_num += 1
                entry = {
                    "layer_id": f"{shot_id}_L{next_num}",
                    "op": op,
                    "backend": backend,
                    "prompt": str(payload.get("prompt") or f"Apply clean {op.replace('_', ' ')} pass preserving continuity.").strip(),
                    "ref": payload.get("ref") or None,
                    "workflow": payload.get("workflow") or None,
                    "enabled": True,
                    "status": "pending",
                    "output": None,
                    "params": payload.get("params") if isinstance(payload.get("params"), dict) else {},
                    "created_at": utc_now_iso(),
                }
                layers.append(entry)
            elif action == "toggle":
                lid = str(payload.get("layer_id") or "")
                layer = next((l for l in layers if l.get("layer_id") == lid), None)
                if layer is None:
                    raise KeyError(f"Layer '{lid}' not found.")
                layer["enabled"] = not bool(layer.get("enabled", True))
            elif action == "update":
                lid = str(payload.get("layer_id") or "")
                layer = next((l for l in layers if l.get("layer_id") == lid), None)
                if layer is None:
                    raise KeyError(f"Layer '{lid}' not found.")
                for field in ("op", "backend", "prompt", "ref", "workflow", "enabled", "params"):
                    if field in payload:
                        layer[field] = payload[field]
                if "prompt" in payload or "op" in payload or "backend" in payload:
                    layer["status"] = "pending"
            elif action == "delete":
                lid = str(payload.get("layer_id") or "")
                shot["layers"] = [l for l in layers if l.get("layer_id") != lid]
            elif action == "reorder":
                lid = str(payload.get("layer_id") or "")
                direction = str(payload.get("direction") or "")
                to_index = payload.get("to_index")
                idx = next((i for i, l in enumerate(layers) if l.get("layer_id") == lid), -1)
                if idx < 0:
                    raise KeyError(f"Layer '{lid}' not found.")
                if to_index is not None:
                    target = max(0, min(len(layers) - 1, int(to_index)))
                elif direction == "up":
                    target = max(0, idx - 1)
                elif direction == "down":
                    target = min(len(layers) - 1, idx + 1)
                else:
                    target = idx
                item = layers.pop(idx)
                layers.insert(target, item)
            else:
                raise ValueError(f"Unknown layer action '{action}'.")

            self.persist_v2v_if_backed()
            return {"ok": True, "v2v_manifest": self.enriched_v2v_session()}

    def editing_room_action(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            action = str(payload.get("action") or "render").strip()
            dry_run = bool(payload.get("dry_run", True))
            shot_id = str(payload.get("shot_id") or "").strip()

            if action == "split":
                input_video = str(payload.get("input_video") or "").strip()
                if not input_video:
                    master = self.find_master_video()
                    if not master:
                        raise FileNotFoundError("No input_video supplied and no master MP4 found in project directory.")
                    input_video = str(master)
                out_dir = str(payload.get("out_dir") or (self.manifest_dir / "edit_session"))
                threshold = str(payload.get("threshold") or 0.35)
                min_shot = str(payload.get("min_shot_sec") or 1.5)
                cmd = [
                    sys.executable,
                    str(SCRIPTS_DIR / "editing_room.py"),
                    "split",
                    input_video,
                    "--out-dir",
                    out_dir,
                    "--threshold",
                    threshold,
                    "--min-shot-sec",
                    min_shot,
                ]
                proc = subprocess.run(cmd, capture_output=True, text=True)
                session_file = Path(out_dir) / "edit_session.json"
                if proc.returncode == 0 and session_file.is_file():
                    self.v2v_manifest_path = session_file.resolve()
                    self.v2v_session = self._init_v2v_session()
                return {
                    "ok": proc.returncode == 0,
                    "action": "split",
                    "command": " ".join(cmd),
                    "stdout": proc.stdout.strip(),
                    "stderr": proc.stderr.strip(),
                    "returncode": proc.returncode,
                    "v2v_manifest": self.enriched_v2v_session(),
                }

            if action == "render":
                # Build an active session JSON filtering only enabled layers so editing_room.py
                # can validate and dry-run/render cleanly even for manifest-derived sessions.
                api_ready = bool(os.environ.get("VIDEO_API_BASE_URL") and os.environ.get("VIDEO_API_KEY"))
                effective_dry = dry_run or (not api_ready)
                manifest = self.load_manifest()
                manifest_assets = manifest.get("assets") or {}

                def resolve_layer_ref(ref_val: str | None) -> str | None:
                    if not ref_val:
                        return None
                    if ref_val in manifest_assets:
                        return str(resolve_asset(self.manifest_dir, manifest_assets, ref_val))
                    p = Path(ref_val)
                    return str(p) if p.is_file() else None

                session_copy = json.loads(json.dumps(self.v2v_session))
                for s in session_copy.get("shots", []):
                    enabled_layers = []
                    for l in s.get("layers", []):
                        if l.get("enabled", True):
                            l_copy = dict(l)
                            l_copy["ref"] = resolve_layer_ref(l.get("ref"))
                            wf_val = l.get("workflow")
                            if wf_val and not Path(wf_val).is_absolute():
                                repo_wf = (REPO_ROOT / wf_val).resolve()
                                if repo_wf.is_file():
                                    l_copy["workflow"] = str(repo_wf)
                            enabled_layers.append(l_copy)
                    s["layers"] = enabled_layers

                if self.v2v_manifest_path and self.v2v_session.get("mode") == "session_file" and not effective_dry:
                    sess_path = self.v2v_manifest_path
                    cmd = [sys.executable, str(SCRIPTS_DIR / "editing_room.py"), "render", str(sess_path)]
                    if shot_id:
                        cmd.extend(["--shots", shot_id])
                    proc = subprocess.run(cmd, capture_output=True, text=True)
                    if proc.returncode == 0:
                        self.v2v_session = self._init_v2v_session()
                else:
                    with tempfile.TemporaryDirectory(prefix="studio_editroom_") as tmp_dir_str:
                        sess_path = Path(tmp_dir_str) / "edit_session.json"
                        sess_path.write_text(json.dumps(session_copy, indent=2), encoding="utf-8")
                        cmd = [sys.executable, str(SCRIPTS_DIR / "editing_room.py"), "render", str(sess_path)]
                        if shot_id:
                            cmd.extend(["--shots", shot_id])
                        if effective_dry:
                            cmd.append("--dry-run")
                        proc = subprocess.run(cmd, capture_output=True, text=True)

                if proc.returncode == 0 and effective_dry:
                    for s in self.v2v_session.get("shots", []):
                        if not shot_id or s.get("id") == shot_id:
                            for l in s.get("layers", []):
                                if l.get("enabled", True) and l.get("status") == "pending":
                                    l["status"] = "dry-run"

                return {
                    "ok": proc.returncode == 0,
                    "action": "render",
                    "dry_run": effective_dry,
                    "command": f"python scripts/editing_room.py render <edit_session.json>{' --shots ' + shot_id if shot_id else ''}{' --dry-run' if effective_dry else ''}",
                    "stdout": proc.stdout.strip(),
                    "stderr": proc.stderr.strip(),
                    "returncode": proc.returncode,
                    "v2v_manifest": self.enriched_v2v_session(),
                }

            if action == "reassemble":
                out_file = str(payload.get("output") or (self.manifest_dir / "renders" / "reassembled_master.mp4"))
                loudnorm = bool(payload.get("loudnorm", False))
                if dry_run:
                    touched = [s["id"] for s in self.v2v_session.get("shots", []) if any(l.get("enabled", True) for l in s.get("layers", []))]
                    cmd_str = f"python scripts/editing_room.py reassemble <edit_session.json> --output {out_file}" + (" --loudnorm" if loudnorm else "")
                    return {
                        "ok": True,
                        "action": "reassemble",
                        "dry_run": True,
                        "command": cmd_str,
                        "stdout": (
                            f"[DRY-RUN] Ready to reassemble {len(self.v2v_session.get('shots', []))} shots "
                            f"({len(touched)} touched: {', '.join(touched) or 'none'}) -> {out_file}"
                        ),
                        "stderr": "",
                        "returncode": 0,
                        "v2v_manifest": self.enriched_v2v_session(),
                    }

                with tempfile.TemporaryDirectory(prefix="studio_reassemble_") as tmp_dir_str:
                    sess_path = Path(tmp_dir_str) / "edit_session.json"
                    sess_path.write_text(json.dumps(self.v2v_session, indent=2), encoding="utf-8")
                    cmd = [
                        sys.executable,
                        str(SCRIPTS_DIR / "editing_room.py"),
                        "reassemble",
                        str(sess_path),
                        "--output",
                        out_file,
                    ]
                    if loudnorm:
                        cmd.append("--loudnorm")
                    proc = subprocess.run(cmd, capture_output=True, text=True)
                return {
                    "ok": proc.returncode == 0,
                    "action": "reassemble",
                    "dry_run": False,
                    "command": " ".join(cmd),
                    "stdout": proc.stdout.strip(),
                    "stderr": proc.stderr.strip(),
                    "returncode": proc.returncode,
                    "v2v_manifest": self.enriched_v2v_session(),
                }

            raise ValueError(f"Unsupported editing room action '{action}'.")


class StudioRequestHandler(BaseHTTPRequestHandler):
    server_version = "OpenCinemaStudio/1.0"

    @property
    def studio_state(self) -> StudioState:
        return self.server.studio_state  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:
        if getattr(self.server, "quiet", False):
            return
        super().log_message(format, *args)

    def _send_json(self, payload: dict[str, Any], status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0:
            return {}
        if length > 25 * 1024 * 1024:
            raise ValueError("Request body exceeds 25 MB limit.")
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _serve_file_with_range(self, file_path: Path, cache_control: str = "no-cache") -> None:
        if not file_path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return

        file_size = file_path.stat().st_size
        mime_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        range_header = self.headers.get("Range")

        start = 0
        end = file_size - 1
        status = HTTPStatus.OK

        if range_header and range_header.startswith("bytes="):
            spec = range_header[6:].split(",", 1)[0].strip()
            try:
                s_part, e_part = spec.split("-", 1)
                if s_part == "":
                    suffix_len = int(e_part)
                    start = max(0, file_size - suffix_len)
                else:
                    start = int(s_part)
                    if e_part:
                        end = min(file_size - 1, int(e_part))
                if start >= file_size or start > end or start < 0:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{file_size}")
                    self.end_headers()
                    return
                status = HTTPStatus.PARTIAL_CONTENT
            except ValueError:
                start, end, status = 0, file_size - 1, HTTPStatus.OK

        content_length = max(0, end - start + 1)
        self.send_response(status)
        self.send_header("Content-Type", mime_type)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(content_length))
        self.send_header("Cache-Control", cache_control)
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
        self.end_headers()

        if self.command == "HEAD" or content_length == 0:
            return

        try:
            with file_path.open("rb") as f:
                f.seek(start)
                remaining = content_length
                while remaining > 0:
                    chunk = f.read(min(131072, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _resolve_media_path(self, kind: str, relpath: str) -> Path | None:
        state = self.studio_state
        relpath = urllib.parse.unquote(relpath).lstrip("/")
        if not relpath:
            return None

        if kind == "asset":
            manifest = state.load_manifest()
            assets = manifest.get("assets") or {}
            if relpath not in assets:
                return None
            p = resolve_asset(state.manifest_dir, assets, relpath)
            return p if p.is_file() else None

        if kind == "thumb":
            shot_id = Path(relpath).stem
            manifest = state.load_manifest()
            return state.ensure_shot_thumbnail(shot_id, manifest)

        if kind in ("clip", "staged", "raw"):
            # Strictly a basename inside renders/staged or renders/clips
            name = Path(relpath).name
            if name != relpath or ".." in relpath:
                return None
            shot_id = Path(name).stem
            if kind == "staged":
                p = state.manifest_dir / "renders" / "staged" / f"{shot_id}.mp4"
                return p if p.is_file() else None
            if kind == "raw":
                p = state.manifest_dir / "renders" / "clips" / f"{shot_id}.mp4"
                return p if p.is_file() else None
            p, _ = state.resolve_clip_path(shot_id, prefer_staged=True)
            return p

        if kind == "master":
            name = Path(relpath).name
            if name != relpath or ".." in relpath:
                return None
            p = (state.manifest_dir / name).resolve()
            if p.parent == state.manifest_dir.resolve() and p.is_file():
                return p
            return None

        if kind == "v2v":
            if not state.v2v_manifest_path:
                return None
            base = state.v2v_manifest_path.parent.resolve()
            candidate = (base / relpath).resolve()
            if candidate.is_relative_to(base) and candidate.is_file():
                return candidate
            return None

        if kind == "mask":
            name = Path(relpath).name
            if name != relpath or ".." in relpath:
                return None
            candidates = [state.mask_cache_dir / name]
            if state.v2v_manifest_path:
                candidates.insert(0, state.v2v_manifest_path.parent / "masks" / name)
            for cand in candidates:
                if cand.is_file():
                    return cand
            return None

        return None

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        try:
            if path == "/api/project":
                self._send_json(self.studio_state.get_project_payload())
                return

            if path == "/api/health":
                self._send_json({"ok": True, "service": "open-cinema-studio"})
                return

            if path == "/api/shot-qc":
                qs = urllib.parse.parse_qs(parsed.query)
                shot_id = (qs.get("shot_id") or [""])[0].strip()
                if not shot_id:
                    self._send_json({"ok": False, "error": "Missing shot_id query param"}, status=HTTPStatus.BAD_REQUEST)
                    return
                self._send_json(self.studio_state.get_shot_qc(shot_id))
                return

            if path == "/favicon.ico":
                self.send_response(HTTPStatus.NO_CONTENT)
                self.end_headers()
                return

            if path.startswith("/media/"):
                rest = path[len("/media/") :]
                if "/" not in rest:
                    self.send_error(HTTPStatus.BAD_REQUEST, "Invalid media path")
                    return
                kind, relpath = rest.split("/", 1)
                resolved = self._resolve_media_path(kind, relpath)
                if resolved is None:
                    self.send_error(HTTPStatus.NOT_FOUND, "Media not found")
                    return
                cache = "public, max-age=300" if kind in ("thumb", "asset") else "no-cache"
                self._serve_file_with_range(resolved, cache_control=cache)
                return

            # Static UI assets under ui/studio/
            rel_ui = "index.html" if path in ("", "/") else path.lstrip("/")
            ui_root = UI_DIR.resolve()
            target = (ui_root / rel_ui).resolve()
            if not target.is_relative_to(ui_root) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "Resource not found")
                return
            self._serve_file_with_range(target, cache_control="no-cache")
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
            if path == "/api/manifest":
                manifest_obj = body.get("manifest") if "manifest" in body else body
                res = self.studio_state.save_manifest(manifest_obj)
                self._send_json(res)
                return

            if path == "/api/generate-at-playhead":
                res = self.studio_state.generate_at_playhead(body)
                self._send_json(res)
                return

            if path == "/api/export-otio":
                res = self.studio_state.export_otio_action(body)
                self._send_json(res)
                return

            if path == "/api/export-nle":
                res = self.studio_state.export_nle_action(body)
                self._send_json(res)
                return

            if path == "/api/editing-room/layer":
                res = self.studio_state.editing_room_layer(body)
                self._send_json(res)
                return

            if path == "/api/editing-room/mask":
                res = self.studio_state.editing_room_mask(body)
                self._send_json(res)
                return

            if path == "/api/editing-room/action":
                res = self.studio_state.editing_room_action(body)
                self._send_json(res)
                return

            self._send_json({"ok": False, "error": f"Unknown endpoint: {path}"}, status=HTTPStatus.NOT_FOUND)
        except (ValueError, KeyError, FileNotFoundError) as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Launch Open Cinema Studio — local browser NLE, Storyboard Studio, and Editing Room."
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        required=True,
        help="Path to a production manifest.json",
    )
    parser.add_argument(
        "--v2v-manifest",
        type=Path,
        default=None,
        help="Optional path to an Editing Room edit_session.json / v2v_manifest.json",
    )
    parser.add_argument("--host", type=str, default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open the system web browser")
    parser.add_argument("--quiet", action="store_true", help="Suppress per-request access logs")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    manifest_path = args.manifest.resolve()
    if not manifest_path.is_file():
        print(f"ERROR: Manifest not found: {manifest_path}", file=sys.stderr)
        return 1
    if not UI_DIR.is_dir():
        print(f"ERROR: Studio UI directory missing: {UI_DIR}", file=sys.stderr)
        return 1

    state = StudioState(manifest_path=manifest_path, v2v_manifest_path=args.v2v_manifest)
    httpd = ThreadingHTTPServer((args.host, args.port), StudioRequestHandler)
    httpd.studio_state = state  # type: ignore[attr-defined]
    httpd.quiet = args.quiet  # type: ignore[attr-defined]

    url = f"http://{args.host}:{args.port}/"
    print(f"Open Cinema Studio listening on {url}", flush=True)
    print(f"  Manifest: {manifest_path}", flush=True)
    if args.v2v_manifest:
        print(f"  V2V Session: {args.v2v_manifest.resolve()}", flush=True)
    print("  Press Ctrl+C to stop.", flush=True)

    if not args.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Open Cinema Studio...", flush=True)
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
