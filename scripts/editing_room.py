#!/usr/bin/env python3
"""Open Editing Room: non-destructive shot-level video-to-video reshoot CLI.

Stdlib-only Python 3.11 + ffmpeg/ffprobe workflow for:
  1. split      - Detect scene cuts, split shots frame-accurately, extract thumbnails, write edit_session.json
  2. add-layer  - Append non-destructive V2V edit layers onto individual shots
  3. render     - Chain pending layers per shot through render_pipeline.py (/v1/videos) or comfy_runner.py (ComfyUI)
  4. reassemble - Normalize and concatenate untouched + edited shots in exact original order
"""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent

VALID_OPS = (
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

COMFY_WORKFLOW_MAP: dict[str, Path] = {
    "relight": REPO_ROOT / "skills" / "comfy-postprod" / "workflows" / "video_relight.json",
    "inpaint": REPO_ROOT / "skills" / "comfy-postprod" / "workflows" / "video_inpaint_remove.json",
    "upscale": REPO_ROOT / "skills" / "comfy-postprod" / "workflows" / "seedvr2_upscale.json",
}

PTS_TIME_RE = re.compile(r"pts_time:(\d+(?:\.\d+)?)")
FORBIDDEN_QUALIFIER_RE = re.compile(r"\bmedium\s+(amplitude|speed)\b", re.IGNORECASE)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_cmd(cmd: list[str], label: str) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip()[-1500:]
        raise RuntimeError(f"{label} failed (exit {proc.returncode}):\n{tail}")
    return proc


def write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.json")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    tmp.replace(path)


def parse_fps(rate_str: str | None) -> float:
    if not rate_str or rate_str == "0/0":
        return 24.0
    if "/" in rate_str:
        num_s, den_s = rate_str.split("/", 1)
        try:
            num = float(num_s)
            den = float(den_s)
            if den > 0 and num > 0:
                return round(num / den, 3)
        except ValueError:
            return 24.0
    try:
        val = float(rate_str)
        return round(val, 3) if val > 0 else 24.0
    except ValueError:
        return 24.0


def probe_video(video_path: Path) -> dict[str, Any]:
    """Probe duration, video geometry, fps, and audio presence via ffprobe."""
    if not video_path.is_file():
        raise FileNotFoundError(f"Input video not found: {video_path}")
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(video_path),
    ]
    proc = run_cmd(cmd, f"ffprobe {video_path.name}")
    info = json.loads(proc.stdout)
    streams = info.get("streams") or []
    fmt = info.get("format") or {}

    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if v_stream is None:
        raise RuntimeError(f"No video stream found in {video_path}")
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    raw_dur = fmt.get("duration") or v_stream.get("duration") or "0"
    duration = float(raw_dur)
    if duration <= 0.0:
        raise RuntimeError(f"Could not determine positive duration for {video_path}")

    width = int(v_stream.get("width") or 1280)
    height = int(v_stream.get("height") or 720)
    fps = parse_fps(v_stream.get("avg_frame_rate") or v_stream.get("r_frame_rate"))

    return {
        "duration_sec": round(duration, 3),
        "width": width,
        "height": height,
        "fps": fps,
        "has_audio": a_stream is not None,
    }


def detect_scene_cuts(
    video_path: Path,
    duration_sec: float,
    threshold: float,
    min_shot_sec: float,
) -> list[float]:
    """Detect scene-change timestamps via ffmpeg showinfo and merge short spans."""
    vf = f"select='gt(scene,{threshold:.4f})',showinfo"
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-i",
        str(video_path),
        "-vf",
        vf,
        "-an",
        "-f",
        "null",
        "-",
    ]
    proc = run_cmd(cmd, f"scene detection ({video_path.name})")

    raw_cuts: list[float] = []
    for line in proc.stderr.splitlines():
        if "pts_time:" not in line:
            continue
        match = PTS_TIME_RE.search(line)
        if match:
            t = float(match.group(1))
            if 0.0 < t < duration_sec:
                raw_cuts.append(t)

    raw_cuts.sort()
    boundaries: list[float] = [0.0]
    for t in raw_cuts:
        if (t - boundaries[-1]) >= min_shot_sec and (duration_sec - t) >= min_shot_sec:
            boundaries.append(round(t, 3))
    boundaries.append(round(duration_sec, 3))
    return boundaries


def extract_shot_clip(
    source_video: Path,
    out_clip: Path,
    start_sec: float,
    duration_sec: float,
    has_audio: bool,
    fps: float,
) -> None:
    """Split a single shot frame-accurately into libx264 CRF 18 + AAC 48kHz stereo."""
    out_clip.parent.mkdir(parents=True, exist_ok=True)
    fps_str = f"{fps:g}"
    if has_audio:
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{start_sec:.3f}",
            "-i",
            str(source_video),
            "-t",
            f"{duration_sec:.3f}",
            "-vf",
            f"fps={fps_str},setsar=1,format=yuv420p",
            "-af",
            "aresample=48000,aformat=channel_layouts=stereo",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-avoid_negative_ts",
            "make_zero",
            str(out_clip),
        ]
    else:
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{start_sec:.3f}",
            "-i",
            str(source_video),
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r=48000:cl=stereo:d={duration_sec:.3f}",
            "-t",
            f"{duration_sec:.3f}",
            "-vf",
            f"fps={fps_str},setsar=1,format=yuv420p",
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-shortest",
            "-avoid_negative_ts",
            "make_zero",
            str(out_clip),
        ]
    run_cmd(cmd, f"extract shot {out_clip.name}")


def extract_mid_thumbnail(clip_path: Path, thumb_path: Path, duration_sec: float) -> None:
    """Extract a baseline JPEG thumbnail from the midpoint of a split shot."""
    thumb_path.parent.mkdir(parents=True, exist_ok=True)
    mid_sec = max(0.0, duration_sec * 0.5)
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{mid_sec:.3f}",
        "-i",
        str(clip_path),
        "-vframes",
        "1",
        "-map_metadata",
        "-1",
        "-pix_fmt",
        "yuvj420p",
        "-q:v",
        "2",
        str(thumb_path),
    ]
    run_cmd(cmd, f"extract thumbnail {thumb_path.name}")


def resolve_session_rel(session_dir: Path, path_str: str) -> Path:
    p = Path(path_str)
    if p.is_absolute():
        return p
    return (session_dir / p).resolve()


def store_path_ref(session_dir: Path, target: Path) -> str:
    resolved = target.resolve()
    try:
        return resolved.relative_to(session_dir.resolve()).as_posix()
    except ValueError:
        return str(resolved)


def load_session(session_file: Path) -> tuple[Path, dict[str, Any]]:
    resolved = session_file.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Session file not found: {resolved}")
    data = json.loads(resolved.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "shots" not in data:
        raise ValueError(f"Invalid edit_session.json: {resolved}")
    return resolved, data


def cmd_split(args: argparse.Namespace) -> int:
    input_video = Path(args.input_video).resolve()
    session_dir = Path(args.out_dir).resolve()
    session_dir.mkdir(parents=True, exist_ok=True)

    meta = probe_video(input_video)
    duration = meta["duration_sec"]
    if args.max_duration_sec > 0 and duration > args.max_duration_sec:
        raise RuntimeError(
            f"Input video duration ({duration:.2f}s) exceeds --max-duration-sec={args.max_duration_sec}. "
            "Pass a larger --max-duration-sec to allow longer footage."
        )

    boundaries = detect_scene_cuts(
        input_video,
        duration_sec=duration,
        threshold=args.threshold,
        min_shot_sec=args.min_shot_sec,
    )

    shots_dir = session_dir / "shots"
    thumbs_dir = session_dir / "thumbs"
    shots: list[dict[str, Any]] = []

    for idx in range(len(boundaries) - 1):
        start_sec = boundaries[idx]
        end_sec = boundaries[idx + 1]
        shot_dur = round(max(0.05, end_sec - start_sec), 3)
        shot_num = idx + 1
        shot_id = f"shot_{shot_num:03d}"

        clip_path = shots_dir / f"{shot_id}.mp4"
        thumb_path = thumbs_dir / f"{shot_id}.jpg"

        extract_shot_clip(
            input_video,
            clip_path,
            start_sec=start_sec,
            duration_sec=shot_dur,
            has_audio=meta["has_audio"],
            fps=meta["fps"],
        )
        extract_mid_thumbnail(clip_path, thumb_path, duration_sec=shot_dur)

        shots.append(
            {
                "id": shot_id,
                "index": shot_num,
                "start_sec": start_sec,
                "end_sec": end_sec,
                "duration_sec": shot_dur,
                "source_clip": f"shots/{shot_id}.mp4",
                "thumb": f"thumbs/{shot_id}.jpg",
                "layers": [],
            }
        )

    session_data: dict[str, Any] = {
        "version": "1.0",
        "created_at": utc_now_iso(),
        "source": {
            "path": str(input_video),
            "duration_sec": duration,
            "width": meta["width"],
            "height": meta["height"],
            "fps": meta["fps"],
            "has_audio": meta["has_audio"],
            "threshold": args.threshold,
            "min_shot_sec": args.min_shot_sec,
        },
        "shots": shots,
    }
    session_file = session_dir / "edit_session.json"
    write_json_atomic(session_file, session_data)

    print(
        f"Split {input_video.name} ({duration:.2f}s, {meta['width']}x{meta['height']} @ {meta['fps']}fps) "
        f"into {len(shots)} shot(s) -> {session_file}"
    )
    for s in shots:
        print(
            f"  {s['id']}: {s['start_sec']:.3f}s -> {s['end_sec']:.3f}s "
            f"({s['duration_sec']:.3f}s) | {s['source_clip']} | {s['thumb']}"
        )
    return 0


def cmd_add_layer(args: argparse.Namespace) -> int:
    session_file, session = load_session(Path(args.session_file))
    session_dir = session_file.parent

    target_shot = next((s for s in session["shots"] if s["id"] == args.shot), None)
    if target_shot is None:
        available = ", ".join(s["id"] for s in session["shots"])
        raise KeyError(f"Shot '{args.shot}' not found in {session_file}. Available: {available}")

    backend = args.backend
    if backend is None:
        backend = "comfy" if (args.workflow or args.op in COMFY_DEFAULT_OPS) else "api"

    ref_stored: str | None = None
    if args.ref:
        ref_path = Path(args.ref).resolve()
        if not ref_path.is_file():
            raise FileNotFoundError(f"Reference image not found: {ref_path}")
        ref_stored = store_path_ref(session_dir, ref_path)

    workflow_stored: str | None = None
    if args.workflow:
        wf_path = Path(args.workflow).resolve()
        if not wf_path.is_file():
            raise FileNotFoundError(f"ComfyUI workflow JSON not found: {wf_path}")
        workflow_stored = store_path_ref(session_dir, wf_path)

    layers = target_shot.setdefault("layers", [])
    layer_idx = len(layers) + 1
    layer_id = f"{target_shot['id']}_L{layer_idx}"

    layer_entry: dict[str, Any] = {
        "layer_id": layer_id,
        "op": args.op,
        "backend": backend,
        "prompt": args.prompt.strip(),
        "ref": ref_stored,
        "workflow": workflow_stored,
        "status": "pending",
        "output": None,
        "created_at": utc_now_iso(),
    }
    layers.append(layer_entry)
    write_json_atomic(session_file, session)

    print(
        f"Added layer {layer_id} to {target_shot['id']} "
        f"[op={args.op}, backend={backend}, ref={ref_stored or 'none'}, workflow={workflow_stored or 'auto'}]"
    )
    return 0


def infer_aspect_ratio(width: int, height: int) -> str:
    if width <= 0 or height <= 0:
        return "16:9"
    ratio = width / height
    known = {
        "16:9": 16 / 9,
        "9:16": 9 / 16,
        "4:3": 4 / 3,
        "3:4": 3 / 4,
        "1:1": 1.0,
        "21:9": 21 / 9,
    }
    for label, target in known.items():
        if abs(ratio - target) < 0.03:
            return label
    g = math.gcd(width, height)
    return f"{width // g}:{height // g}"


def sanitize_h3_text(text: str) -> str:
    """Replace forbidden MiniMax H3 qualifiers with compliant camera qualifiers."""
    return FORBIDDEN_QUALIFIER_RE.sub(lambda m: f"slow {m.group(1).lower()}", text).strip()


def build_h3_full_reference_prompt(
    op: str,
    instruction: str,
    duration_sec: int,
    has_ref_image: bool,
) -> str:
    """Compile a valid 6-section MiniMax H3 Full-Reference V2V prompt."""
    clean_instr = sanitize_h3_text(instruction) or f"Apply {op} edit cleanly."

    retention_rules = {
        "swap_person": (
            "Preserve camera framing, lens motion, blocking trajectories, scene lighting, background architecture, "
            "and temporal timing strictly from <Video 1>; replace only the target performer's identity and wardrobe"
            + (" using <Picture 1>." if has_ref_image else ".")
        ),
        "change_angle": (
            "Preserve subject identities, wardrobe, environment layout, lighting mood, and beat timing from <Video 1>; "
            "re-render from the requested camera angle with natural spatial parallax."
        ),
        "change_location": (
            "Preserve subject performance, facial expressions, pose timing, and foreground framing from <Video 1>; "
            "replace only the surrounding environment"
            + (" matching <Picture 1>." if has_ref_image else ".")
        ),
        "move_camera": (
            "Preserve subject performance, wardrobe, props, and spatial staging from <Video 1>; "
            "apply only the requested continuous camera trajectory."
        ),
        "relight": (
            "Preserve subject identity, blocking, framing, and motion timing strictly from <Video 1>; "
            "transform only key/fill light direction, color temperature, and shadow falloff."
        ),
        "inpaint": (
            "Preserve all unmasked subjects, motion, lighting, and camera movement strictly from <Video 1>; "
            "remove or cleanly fill only the targeted object or region."
        ),
        "upscale": (
            "Preserve composition, motion timing, subject identity, and color palette strictly from <Video 1>; "
            "enhance micro-detail, edge crispness, and temporal stability."
        ),
        "reframe": (
            "Preserve subject identity, performance, lighting, and beat timing from <Video 1>; "
            "adapt framing and compositional headroom to the target aspect without distorting geometry."
        ),
    }

    subject_lines = ["<Video 1>: Primary source shot providing base motion, timing, and scene structure."]
    if has_ref_image:
        subject_lines.append("<Picture 1>: Visual target reference guiding the requested transformation.")

    retention = retention_rules.get(
        op,
        "Preserve untouched elements, timing, and motion continuity from <Video 1> while applying the requested edit.",
    )

    return "\n\n".join(
        [
            "subject_definitions:\n" + "\n".join(subject_lines),
            f"summary:\nNon-destructive {op} reshoot over {duration_sec}s: {clean_instr}",
            f"retention_analysis:\n{retention}",
            (
                "detailed_description:\n"
                f"[Shot 1] Continuous {duration_sec}-second shot driven by <Video 1>. "
                f"{clean_instr} All unedited foreground/background geometry, pacing, and lighting continuity remain coherent across the entire take."
            ),
            "overall_soundscape:\nNatural ambient room tone and diegetic physical foley synchronized to the visible action in <Video 1>.",
            "non_diegetic_music:\nN/A",
        ]
    )


def render_api_layer(
    shot: dict[str, Any],
    layer: dict[str, Any],
    input_clip: Path,
    out_clip: Path,
    session_dir: Path,
    source_meta: dict[str, Any],
    dry_run: bool,
    force: bool,
) -> None:
    """Render one layer via scripts/render_pipeline.py using a temporary full-reference manifest."""
    layer_id = layer["layer_id"]
    target_dur = float(shot["duration_sec"])
    api_dur = max(4, min(15, int(round(target_dur))))
    if api_dur != round(target_dur):
        print(
            f"  [{layer_id}] Note: source duration {target_dur:.2f}s clamped to {api_dur}s for /v1/videos schema.",
            flush=True,
        )

    assets: dict[str, str] = {"src_video": str(input_clip.resolve())}
    ref_images: list[str] = []
    if layer.get("ref"):
        ref_path = resolve_session_rel(session_dir, layer["ref"])
        assets["target_ref"] = str(ref_path)
        ref_images.append("target_ref")

    aspect_ratio = infer_aspect_ratio(int(source_meta["width"]), int(source_meta["height"]))
    prompt_text = build_h3_full_reference_prompt(
        op=layer["op"],
        instruction=layer.get("prompt", ""),
        duration_sec=api_dur,
        has_ref_image=bool(ref_images),
    )

    manifest = {
        "project": f"editing_room_{layer_id}",
        "defaults": {
            "aspect_ratio": aspect_ratio,
            "resolution": "1080p" if int(source_meta["height"]) >= 1080 else "768p",
            "fps": int(round(float(source_meta.get("fps", 24)))),
        },
        "assets": assets,
        "shots": [
            {
                "id": layer_id,
                "act": 1,
                "category": "cinematic",
                "mode": "full-reference",
                "duration_sec": api_dur,
                "aspect_ratio": aspect_ratio,
                "reference_videos": ["src_video"],
                "reference_images": ref_images,
                "prompt": prompt_text,
            }
        ],
    }

    with tempfile.TemporaryDirectory(prefix=f"editroom_{layer_id}_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        manifest_path = tmp_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        cmd = [sys.executable, str(SCRIPTS_DIR / "render_pipeline.py"), str(manifest_path)]
        if dry_run:
            cmd.append("--dry-run")
        elif force:
            cmd.append("--force")

        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.stdout:
            for line in proc.stdout.splitlines():
                print(f"    {line}", flush=True)
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(f"render_pipeline.py failed for {layer_id}:\n{err}")

        if not dry_run:
            rendered_clip = tmp_dir / "renders" / "clips" / f"{layer_id}.mp4"
            if not rendered_clip.is_file():
                raise RuntimeError(f"Expected rendered clip not found: {rendered_clip}")
            out_clip.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(rendered_clip, out_clip)


def resolve_comfy_workflow_and_sets(
    layer: dict[str, Any],
    session_dir: Path,
    source_meta: dict[str, Any],
) -> tuple[Path, list[str]]:
    """Resolve ComfyUI workflow path and built-in node overrides for a layer."""
    op = layer["op"]
    prompt = (layer.get("prompt") or "").strip()
    width = int(source_meta["width"])
    height = int(source_meta["height"])
    fps = float(source_meta.get("fps", 24.0))

    if layer.get("workflow"):
        wf_path = resolve_session_rel(session_dir, layer["workflow"])
        return wf_path, []

    wf_path = COMFY_WORKFLOW_MAP.get(op)
    if wf_path is None:
        raise ValueError(
            f"No default ComfyUI workflow mapped for op '{op}'. "
            "Pass --workflow <json_path> when adding this layer with --backend comfy."
        )

    overrides: list[str] = []
    if op == "relight":
        if prompt:
            overrides.append(f"4.text={prompt}")
        overrides.extend([f"6.width={width}", f"6.height={height}", f"12.frame_rate={fps:g}"])
    elif op == "inpaint":
        overrides.extend([f"4.width={width}", f"4.height={height}", f"5.frame_rate={fps:g}"])
        if prompt.startswith("[") and prompt.endswith("]"):
            overrides.append(f"3.coordinates_positive={prompt}")
    elif op == "upscale":
        overrides.append(f"5.frame_rate={fps:g}")
        lowered = prompt.lower()
        if "1080" in lowered:
            overrides.append("4.resolution=1080")
        elif "4k" in lowered or "2160" in lowered:
            overrides.append("4.resolution=2160")

    return wf_path, overrides


def render_comfy_layer(
    layer: dict[str, Any],
    input_clip: Path,
    out_clip: Path,
    session_dir: Path,
    source_meta: dict[str, Any],
    dry_run: bool,
) -> None:
    """Render one layer via scripts/comfy_runner.py."""
    layer_id = layer["layer_id"]
    wf_path, overrides = resolve_comfy_workflow_and_sets(layer, session_dir, source_meta)
    if not wf_path.is_file():
        raise FileNotFoundError(f"ComfyUI workflow not found: {wf_path}")

    cmd = [
        sys.executable,
        str(SCRIPTS_DIR / "comfy_runner.py"),
        "--workflow",
        str(wf_path),
        "--input",
        str(input_clip),
    ]
    for ov in overrides:
        cmd.extend(["--set", ov])

    if dry_run:
        cmd.append("--dry-run")
    else:
        out_clip.parent.mkdir(parents=True, exist_ok=True)
        cmd.extend(["--output", str(out_clip)])

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.stderr:
        for line in proc.stderr.splitlines():
            print(f"    {line}", flush=True)
    if dry_run and proc.stdout:
        print(f"    [dry-run] comfy_runner.py validated workflow {wf_path.name} ({len(proc.stdout)} bytes JSON).", flush=True)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"comfy_runner.py failed for {layer_id}:\n{err}")

    if not dry_run and not out_clip.is_file():
        raise RuntimeError(f"Expected ComfyUI output not found: {out_clip}")


def cmd_render(args: argparse.Namespace) -> int:
    session_file, session = load_session(Path(args.session_file))
    session_dir = session_file.parent
    source_meta = session["source"]

    selected_ids: set[str] | None = None
    if args.shots:
        selected_ids = {s.strip() for s in args.shots.split(",") if s.strip()}
        known_ids = {s["id"] for s in session["shots"]}
        unknown = sorted(selected_ids - known_ids)
        if unknown:
            raise KeyError(f"Unknown shot ID(s) in --shots: {', '.join(unknown)}")

    target_shots = [
        s
        for s in session["shots"]
        if (s.get("layers") or []) and (selected_ids is None or s["id"] in selected_ids)
    ]

    if not target_shots:
        print("No shots with edit layers matched; nothing to render.")
        return 0

    layers_dir = session_dir / "layers"
    rendered_count = 0
    skipped_count = 0

    for shot in target_shots:
        sid = shot["id"]
        source_clip = resolve_session_rel(session_dir, shot["source_clip"])
        if not source_clip.is_file():
            raise FileNotFoundError(f"[{sid}] Missing source clip: {source_clip}")

        prev_clip = source_clip
        prev_was_dry = False
        upstream_rerendered = False

        for layer in shot["layers"]:
            lid = layer["layer_id"]
            out_clip = layers_dir / f"{lid}.mp4"
            needs_render = (
                args.force
                or upstream_rerendered
                or layer.get("status") != "completed"
                or not out_clip.is_file()
                or out_clip.stat().st_size <= 10_000
            )

            if not needs_render and not args.dry_run:
                print(f"[{lid}] Already completed ({out_clip.name}); skipping.")
                prev_clip = out_clip
                skipped_count += 1
                continue

            # In dry-run, earlier unrendered layers won't have files on disk yet; keep
            # API manifest validation happy by referencing the latest existing clip on disk.
            manifest_input = source_clip if (args.dry_run and prev_was_dry and not prev_clip.is_file()) else prev_clip
            note = (
                f" (manifest dry-run using {manifest_input.name})"
                if (layer["backend"] == "api" and manifest_input != prev_clip)
                else ""
            )

            print(
                f"[{lid}] {'[DRY-RUN] ' if args.dry_run else ''}op={layer['op']} "
                f"backend={layer['backend']} input={prev_clip.name} -> {out_clip.name}{note}",
                flush=True,
            )

            if layer["backend"] == "api":
                render_api_layer(
                    shot=shot,
                    layer=layer,
                    input_clip=manifest_input,
                    out_clip=out_clip,
                    session_dir=session_dir,
                    source_meta=source_meta,
                    dry_run=args.dry_run,
                    force=args.force,
                )
            elif layer["backend"] == "comfy":
                render_comfy_layer(
                    layer=layer,
                    input_clip=prev_clip,
                    out_clip=out_clip,
                    session_dir=session_dir,
                    source_meta=source_meta,
                    dry_run=args.dry_run,
                )
            else:
                raise ValueError(f"[{lid}] Unsupported backend: {layer['backend']}")

            if args.dry_run:
                prev_was_dry = True
            else:
                layer["status"] = "completed"
                layer["output"] = f"layers/{lid}.mp4"
                layer["rendered_at"] = utc_now_iso()
                write_json_atomic(session_file, session)
                upstream_rerendered = True

            prev_clip = out_clip
            rendered_count += 1

    print(
        f"Render {'dry-run ' if args.dry_run else ''}complete: "
        f"{rendered_count} layer(s) processed, {skipped_count} skipped."
    )
    return 0


def select_latest_shot_clip(session_dir: Path, shot: dict[str, Any]) -> tuple[Path, str]:
    """Return the latest completed layer output if available, else the untouched source_clip."""
    for layer in reversed(shot.get("layers") or []):
        if layer.get("status") == "completed" and layer.get("output"):
            candidate = resolve_session_rel(session_dir, layer["output"])
            if candidate.is_file() and candidate.stat().st_size > 1000:
                return candidate, layer["layer_id"]
    return resolve_session_rel(session_dir, shot["source_clip"]), "source"


def normalize_for_concat(
    src_clip: Path,
    staged_clip: Path,
    width: int,
    height: int,
    fps: float,
    target_duration: float | None = None,
) -> None:
    """Normalize resolution, fps, pixel format, and stereo 48kHz AAC for glitch-free concat."""
    staged_clip.parent.mkdir(parents=True, exist_ok=True)
    meta = probe_video(src_clip)
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},"
        f"fps={fps:g},setsar=1,format=yuv420p"
    )
    trim_args = ["-t", f"{target_duration:.3f}"] if target_duration is not None else []

    if meta["has_audio"]:
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(src_clip),
            *trim_args,
            "-vf",
            vf,
            "-af",
            "aresample=48000,aformat=channel_layouts=stereo",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(staged_clip),
        ]
    else:
        dur = target_duration if target_duration is not None else meta["duration_sec"]
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            str(src_clip),
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r=48000:cl=stereo:d={dur:.3f}",
            *trim_args,
            "-vf",
            vf,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-shortest",
            str(staged_clip),
        ]
    run_cmd(cmd, f"normalize {src_clip.name}")


def cmd_reassemble(args: argparse.Namespace) -> int:
    session_file, session = load_session(Path(args.session_file))
    session_dir = session_file.parent
    source_meta = session["source"]
    width = int(source_meta["width"])
    height = int(source_meta["height"])
    fps = float(source_meta["fps"])

    out_master = Path(args.output).resolve()
    out_master.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="editroom_reassemble_") as tmp_dir_str:
        staged_dir = Path(tmp_dir_str)
        staged_paths: list[Path] = []

        for shot in session["shots"]:
            sid = shot["id"]
            chosen_path, tag = select_latest_shot_clip(session_dir, shot)
            if not chosen_path.is_file():
                raise FileNotFoundError(f"[{sid}] Missing clip for reassembly: {chosen_path}")

            staged = staged_dir / f"{sid}.mp4"
            normalize_for_concat(
                chosen_path,
                staged,
                width=width,
                height=height,
                fps=fps,
                target_duration=float(shot["duration_sec"]) if tag != "source" else None,
            )
            staged_paths.append(staged)
            print(f"  [{sid}] staged from {tag} ({chosen_path.name})", flush=True)

        concat_txt = staged_dir / "concat.txt"
        concat_txt.write_text(
            "\n".join(f"file '{p.as_posix()}'" for p in staged_paths),
            encoding="utf-8",
        )

        if args.loudnorm:
            cmd = [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_txt),
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-af",
                "loudnorm=I=-16:TP=-1.5:LRA=11",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-movflags",
                "+faststart",
                str(out_master),
            ]
        else:
            cmd = [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_txt),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(out_master),
            ]
        run_cmd(cmd, "reassemble concat")

    final_meta = probe_video(out_master)
    print(
        f"Reassembled master MP4: {out_master} "
        f"({final_meta['width']}x{final_meta['height']} @ {final_meta['fps']}fps, "
        f"{final_meta['duration_sec']:.3f}s)"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Open Editing Room: non-destructive shot-level V2V reshoot CLI."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_split = sub.add_parser("split", help="Detect scene cuts, split shots, extract thumbnails, write edit_session.json")
    p_split.add_argument("input_video", type=Path, help="Path to source video file")
    p_split.add_argument("--out-dir", type=Path, required=True, help="Session output directory")
    p_split.add_argument("--threshold", type=float, default=0.35, help="ffmpeg scene change threshold (default: 0.35)")
    p_split.add_argument("--min-shot-sec", type=float, default=1.5, help="Merge cuts shorter than this duration (default: 1.5s)")
    p_split.add_argument("--max-duration-sec", type=float, default=600.0, help="Max allowed input duration in seconds (default: 600)")
    p_split.set_defaults(func=cmd_split)

    p_add = sub.add_parser("add-layer", help="Append a non-destructive edit layer onto a shot")
    p_add.add_argument("session_file", type=Path, help="Path to <session_dir>/edit_session.json")
    p_add.add_argument("--shot", required=True, help="Target shot ID (e.g. shot_001)")
    p_add.add_argument("--op", required=True, choices=VALID_OPS, help="V2V edit operation")
    p_add.add_argument("--prompt", required=True, help="Edit instruction or parameters")
    p_add.add_argument("--ref", type=Path, default=None, help="Optional reference image path")
    p_add.add_argument(
        "--backend",
        choices=["api", "comfy"],
        default=None,
        help="Execution backend (defaults to comfy for relight/inpaint/upscale or --workflow, else api)",
    )
    p_add.add_argument("--workflow", type=Path, default=None, help="Optional explicit ComfyUI API workflow JSON")
    p_add.set_defaults(func=cmd_add_layer)

    p_render = sub.add_parser("render", help="Render pending edit layers sequentially per shot")
    p_render.add_argument("session_file", type=Path, help="Path to <session_dir>/edit_session.json")
    p_render.add_argument("--shots", type=str, default="", help="Comma-separated shot IDs to render (e.g. shot_001,shot_003)")
    p_render.add_argument("--dry-run", action="store_true", help="Validate and print payloads/workflows without network calls")
    p_render.add_argument("--force", action="store_true", help="Re-render layers even if already completed")
    p_render.set_defaults(func=cmd_render)

    p_reassemble = sub.add_parser("reassemble", help="Concatenate edited and untouched shots into final master MP4")
    p_reassemble.add_argument("session_file", type=Path, help="Path to <session_dir>/edit_session.json")
    p_reassemble.add_argument("--output", type=Path, required=True, help="Output master MP4 path")
    p_reassemble.add_argument("--loudnorm", action="store_true", help="Apply EBU R128 loudness normalization (-16 LUFS)")
    p_reassemble.set_defaults(func=cmd_reassemble)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
