#!/usr/bin/env python3
"""Open Motion Control & Recast (Character Swap) CLI (pure Python 3.11+ stdlib).

Subcommands:
  - drive  : Transfer performance/pose motion from a driving video onto a static character hero plate.
  - recast : Swap the performer in a source video with a target character while preserving lighting & scene.
"""

from __future__ import annotations

import argparse
import json
import math
import shlex
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
WORKFLOWS_DIR = REPO_ROOT / "skills" / "motion-control" / "workflows"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import comfy_runner  # noqa: E402
import editing_room  # noqa: E402
import render_pipeline  # noqa: E402

MOTION_TYPE_GUIDANCE: dict[str, str] = {
    "dance": "rhythmic full-body choreography, weight transfers, arm extensions, and synchronized footwork",
    "gesture": "expressive upper-body hand gestures, head turns, shoulder cadence, and conversational posture shifts",
    "combat": "explosive martial stances, crisp strikes, defensive pivots, and dynamic torso recoil",
    "walk-cycle": "natural bipedal stride cadence, hip counter-rotation, arm swing, and grounded foot placement",
    "custom": "full-body skeletal pose trajectory, limb articulation, and temporal pacing",
}


def probe_video_optional(video_path: Path) -> dict[str, Any] | None:
    """Inspect duration, width, height, and fps via ffprobe when file and ffprobe exist."""
    if not video_path.is_file() or not shutil.which("ffprobe"):
        return None
    try:
        return editing_room.probe_video(video_path)
    except Exception:
        return None


def infer_aspect_from_meta(meta: dict[str, Any] | None, override: str | None) -> str:
    if override:
        return override
    if meta:
        return editing_room.infer_aspect_ratio(int(meta["width"]), int(meta["height"]))
    return "16:9"


def clamp_h3_duration(duration_sec: float | None, override: int | None) -> int:
    if override is not None:
        return max(4, min(15, int(override)))
    if duration_sec is not None and duration_sec > 0:
        return max(4, min(15, int(round(duration_sec))))
    return 6


def build_drive_manifest(
    *,
    character_path: Path,
    motion_video_path: Path,
    motion_type: str,
    prompt_note: str,
    aspect_ratio: str,
    duration_sec: int,
    fps: float,
    resolution_label: str,
) -> dict[str, Any]:
    """Build a render_pipeline.py full-reference manifest for Motion Control (drive)."""
    clean_note = editing_room.sanitize_h3_text(prompt_note) if prompt_note else ""
    motion_desc = MOTION_TYPE_GUIDANCE.get(motion_type, MOTION_TYPE_GUIDANCE["custom"])
    extra_clause = f" {clean_note}" if clean_note else ""

    prompt = "\n\n".join(
        [
            "subject_definitions:\n"
            "<Picture 1>: Hero character plate defining exact facial identity, proportions, costume, and silhouette.\n"
            "<Video 1>: Driving motion reference supplying skeletal pose trajectory, rhythm, and timing.",
            f"summary:\nMotion-controlled {motion_type} performance over {duration_sec}s driving <Picture 1> with <Video 1>.{extra_clause}",
            "retention_analysis:\n"
            "Lock facial identity, wardrobe details, textures, and color palette strictly to <Picture 1>. "
            f"Transfer {motion_desc} and exact beat timing from <Video 1> without morphing character anatomy.",
            "detailed_description:\n"
            f"[Shot 1] Continuous {duration_sec}-second performance clip. The character from <Picture 1> executes the "
            f"{motion_desc} extracted from <Video 1>.{extra_clause} Camera holds steady framing with coherent contact shadows and crisp motion clarity.",
            "overall_soundscape:\nNatural room acoustics and physical movement foley (footsteps, fabric rustle) timed to the action in <Video 1>.",
            "non_diegetic_music:\nN/A",
        ]
    )

    return {
        "project": f"motion_drive_{motion_type}",
        "defaults": {
            "aspect_ratio": aspect_ratio,
            "resolution": resolution_label,
            "fps": int(round(fps)),
        },
        "assets": {
            "character_plate": str(character_path),
            "motion_clip": str(motion_video_path),
        },
        "shots": [
            {
                "id": "drive_01",
                "act": 1,
                "category": "cinematic",
                "mode": "full-reference",
                "duration_sec": duration_sec,
                "aspect_ratio": aspect_ratio,
                "reference_images": ["character_plate"],
                "reference_videos": ["motion_clip"],
                "prompt": prompt,
            }
        ],
    }


def build_recast_manifest(
    *,
    source_video_path: Path,
    target_character_path: Path,
    prompt_note: str,
    aspect_ratio: str,
    duration_sec: int,
    fps: float,
    resolution_label: str,
) -> dict[str, Any]:
    """Build a render_pipeline.py full-reference manifest for Recast (character swap)."""
    instruction = prompt_note.strip() or (
        "Swap the primary performer in <Video 1> with the character in <Picture 1>, "
        "preserving exact body blocking, scene lighting, shadows, and background environment."
    )
    prompt = editing_room.build_h3_full_reference_prompt(
        op="swap_person",
        instruction=instruction,
        duration_sec=duration_sec,
        has_ref_image=True,
    )
    return {
        "project": "motion_recast_swap",
        "defaults": {
            "aspect_ratio": aspect_ratio,
            "resolution": resolution_label,
            "fps": int(round(fps)),
        },
        "assets": {
            "source_video": str(source_video_path),
            "target_character": str(target_character_path),
        },
        "shots": [
            {
                "id": "recast_01",
                "act": 1,
                "category": "cinematic",
                "mode": "full-reference",
                "duration_sec": duration_sec,
                "aspect_ratio": aspect_ratio,
                "reference_videos": ["source_video"],
                "reference_images": ["target_character"],
                "prompt": prompt,
            }
        ],
    }


def build_editing_room_layer_bundle(
    *,
    session_file: str,
    shot_id: str,
    target_character_path: Path,
    prompt_note: str,
    backend: str,
    workflow_path: Path | None,
) -> dict[str, Any]:
    """Emit a drop-in swap_person layer CLI command and JSON object for scripts/editing_room.py."""
    clean_prompt = editing_room.sanitize_h3_text(prompt_note) if prompt_note else (
        "Replace the primary performer in <Video 1> with the character from <Picture 1>, "
        "preserving exact body timing, camera motion, lighting, and background."
    )
    er_backend = "comfy" if backend == "comfy" else "api"
    cmd_parts = [
        "python",
        "scripts/editing_room.py",
        "add-layer",
        session_file,
        "--shot",
        shot_id,
        "--op",
        "swap_person",
        "--backend",
        er_backend,
        "--ref",
        str(target_character_path),
        "--prompt",
        clean_prompt,
    ]
    if er_backend == "comfy" and workflow_path is not None:
        cmd_parts.extend(["--workflow", workflow_path.as_posix()])

    layer_json = {
        "layer_id": f"{shot_id}_L1",
        "op": "swap_person",
        "backend": er_backend,
        "prompt": clean_prompt,
        "ref": str(target_character_path),
        "workflow": workflow_path.as_posix() if (er_backend == "comfy" and workflow_path) else None,
        "status": "pending",
        "output": None,
    }
    cli_command = " ".join(shlex.quote(p) for p in cmd_parts)
    return {
        "editing_room_command": cli_command,
        "layer_json": layer_json,
    }


def patch_motion_workflow(
    workflow: dict[str, Any],
    *,
    portrait_ref: str,
    driving_video_ref: str,
    output_prefix: str,
    width: int,
    height: int,
    fps: float,
    duration_sec: float,
    seed: int,
    prompt_text: str | None = None,
    subject_coords: str | None = None,
) -> dict[str, Any]:
    """Replace placeholder tokens and apply geometry/timing parameters on motion workflows."""
    patched = json.loads(json.dumps(workflow))
    replacements = {
        "__PORTRAIT_IMAGE__": portrait_ref,
        "__DRIVING_VIDEO__": driving_video_ref,
        "__OUTPUT_PREFIX__": output_prefix,
    }
    frame_len = max(17, int(round(duration_sec * fps)))
    # Wan VACE expects frame length of form 4k+1
    wan_length = ((frame_len - 1) // 4) * 4 + 1

    for node in patched.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        for k, v in list(inputs.items()):
            if isinstance(v, str):
                for tok, repl in replacements.items():
                    if tok in v:
                        v = v.replace(tok, repl)
                inputs[k] = v

        ctype = node.get("class_type", "")
        title = str((node.get("_meta") or {}).get("title", "")).lower()
        if ctype == "VHS_LoadVideo":
            inputs["force_rate"] = int(round(fps))
        elif ctype == "MimicMotionSampler":
            inputs["seed"] = int(seed)
            inputs["fps"] = int(round(fps))
        elif ctype == "WanVaceToVideo":
            inputs["width"] = int(width)
            inputs["height"] = int(height)
            inputs["length"] = int(wan_length)
        elif ctype == "KSampler":
            inputs["seed"] = int(seed)
        elif ctype == "Sam2Segmentation" and subject_coords:
            inputs["coordinates_positive"] = subject_coords
        elif ctype == "CLIPTextEncode" and prompt_text and "positive" in title:
            inputs["text"] = prompt_text
        elif ctype == "VHS_VideoCombine":
            inputs["frame_rate"] = float(fps)

    return patched


def dispatch_comfy_motion(
    *,
    wf_path: Path,
    character_path: Path,
    video_path: Path,
    output_path: Path,
    comfy_url: str | None,
    width: int,
    height: int,
    fps: float,
    duration_sec: float,
    seed: int,
    prompt_text: str | None,
    subject_coords: str | None,
    dry_run: bool,
    plan: dict[str, Any],
) -> int:
    workflow = comfy_runner.load_workflow(wf_path)
    patched_dry = patch_motion_workflow(
        workflow,
        portrait_ref=character_path.name if dry_run else str(character_path),
        driving_video_ref=video_path.name if dry_run else str(video_path),
        output_prefix=output_path.stem,
        width=width,
        height=height,
        fps=fps,
        duration_sec=duration_sec,
        seed=seed,
        prompt_text=prompt_text,
        subject_coords=subject_coords,
    )
    class_types = comfy_runner.validate_workflow_graph(patched_dry)

    if dry_run:
        print(
            json.dumps(
                {
                    "plan": plan,
                    "workflow_file": str(wf_path),
                    "validated_node_types": class_types,
                    "patched_workflow": patched_dry,
                },
                indent=2,
            )
        )
        return 0

    base_url = comfy_runner.resolve_comfy_url(comfy_url)
    char_up = comfy_runner.http_upload_multipart(base_url, character_path.resolve())
    char_name = (
        f"{char_up['subfolder']}/{char_up['name']}"
        if char_up.get("subfolder")
        else str(char_up.get("name") or character_path.name)
    )
    vid_up = comfy_runner.http_upload_multipart(base_url, video_path.resolve())
    vid_name = (
        f"{vid_up['subfolder']}/{vid_up['name']}"
        if vid_up.get("subfolder")
        else str(vid_up.get("name") or video_path.name)
    )

    live_wf = patch_motion_workflow(
        workflow,
        portrait_ref=char_name,
        driving_video_ref=vid_name,
        output_prefix=output_path.stem,
        width=width,
        height=height,
        fps=fps,
        duration_sec=duration_sec,
        seed=seed,
        prompt_text=prompt_text,
        subject_coords=subject_coords,
    )
    comfy_runner.validate_workflow_graph(live_wf)

    client_id = uuid.uuid4().hex
    resp = comfy_runner.http_post_json(
        f"{base_url}/prompt",
        {"prompt": live_wf, "client_id": client_id},
    )
    prompt_id = str(resp.get("prompt_id") or "")
    if not prompt_id:
        raise RuntimeError(f"ComfyUI /prompt did not return a prompt_id: {resp}")

    outputs = comfy_runner.wait_for_prompt_outputs(
        base_url=base_url,
        prompt_id=prompt_id,
        poll_interval=2.0,
        timeout_sec=1800,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    for idx, rec in enumerate(outputs):
        raw_bytes = comfy_runner.download_view_file(
            base_url=base_url,
            filename=rec["filename"],
            subfolder=rec["subfolder"],
            file_type=rec["type"],
        )
        dest = (
            output_path
            if len(outputs) == 1
            else output_path.with_name(f"{output_path.stem}_{idx + 1:02d}{output_path.suffix}")
        )
        dest.write_bytes(raw_bytes)
        print(f"Saved motion output ({len(raw_bytes)} bytes) -> {dest}")
    return 0


def handle_drive(args: argparse.Namespace) -> int:
    if not args.dry_run:
        if not args.character.is_file():
            print(f"[error] Character plate not found: {args.character}", file=sys.stderr)
            return 1
        if not args.motion_video.is_file():
            print(f"[error] Motion video not found: {args.motion_video}", file=sys.stderr)
            return 1

    meta = probe_video_optional(args.motion_video)
    aspect_ratio = infer_aspect_from_meta(meta, args.aspect_ratio)
    fps = float(args.fps or (meta["fps"] if meta else 24.0))
    width = int(meta["width"]) if meta else (768 if aspect_ratio == "9:16" else 1280)
    height = int(meta["height"]) if meta else (1344 if aspect_ratio == "9:16" else 720)
    dur_h3 = clamp_h3_duration(meta["duration_sec"] if meta else None, args.duration)
    res_label = "1080p" if max(width, height) >= 1080 else "768p"

    plan = {
        "subcommand": "drive",
        "backend": args.backend,
        "motion_type": args.motion_type,
        "character": str(args.character),
        "motion_video": str(args.motion_video),
        "probed_motion_video": meta,
        "aspect_ratio": aspect_ratio,
        "resolution": f"{width}x{height}",
        "fps": fps,
        "duration_sec": dur_h3,
    }

    if args.backend == "api":
        manifest = build_drive_manifest(
            character_path=args.character,
            motion_video_path=args.motion_video,
            motion_type=args.motion_type,
            prompt_note=args.prompt or "",
            aspect_ratio=aspect_ratio,
            duration_sec=dur_h3,
            fps=fps,
            resolution_label=res_label,
        )
        shot = manifest["shots"][0]
        api_payload_preview = render_pipeline.build_payload(
            shot=shot,
            defaults=manifest["defaults"],
            model=args.model,
            schema=args.schema,
            first_frame_ref=None,
            last_frame_ref=None,
            extra_refs=[str(args.character)],
            video_refs=[str(args.motion_video)],
        )
        manifest_path = args.out_manifest or args.output.with_suffix(".manifest.json")

        if args.dry_run:
            print(
                json.dumps(
                    {
                        "plan": plan,
                        "manifest_path": str(manifest_path),
                        "manifest": manifest,
                        "render_pipeline_payload_preview": api_payload_preview,
                    },
                    indent=2,
                )
            )
            return 0

        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Wrote Motion Control manifest -> {manifest_path}")
        if args.execute:
            proc = subprocess.run([sys.executable, str(SCRIPTS_DIR / "render_pipeline.py"), str(manifest_path)])
            return proc.returncode
        return 0

    wf_path = WORKFLOWS_DIR / "mimicmotion_pose_drive.json"
    return dispatch_comfy_motion(
        wf_path=wf_path,
        character_path=args.character,
        video_path=args.motion_video,
        output_path=args.output,
        comfy_url=args.comfy_url,
        width=width,
        height=height,
        fps=fps,
        duration_sec=float(meta["duration_sec"] if meta else dur_h3),
        seed=args.seed,
        prompt_text=None,
        subject_coords=None,
        dry_run=args.dry_run,
        plan=plan,
    )


def handle_recast(args: argparse.Namespace) -> int:
    if not args.dry_run and not args.emit_editing_room_layer:
        if not args.source_video.is_file():
            print(f"[error] Source video not found: {args.source_video}", file=sys.stderr)
            return 1
        if not args.target_character.is_file():
            print(f"[error] Target character plate not found: {args.target_character}", file=sys.stderr)
            return 1

    meta = probe_video_optional(args.source_video)
    aspect_ratio = infer_aspect_from_meta(meta, args.aspect_ratio)
    fps = float(args.fps or (meta["fps"] if meta else 24.0))
    width = int(meta["width"]) if meta else (768 if aspect_ratio == "9:16" else 1280)
    height = int(meta["height"]) if meta else (1344 if aspect_ratio == "9:16" else 720)
    dur_h3 = clamp_h3_duration(meta["duration_sec"] if meta else None, args.duration)
    res_label = "1080p" if max(width, height) >= 1080 else "768p"

    wf_path = WORKFLOWS_DIR / "wan22_vace_recast.json"

    if args.emit_editing_room_layer:
        bundle = build_editing_room_layer_bundle(
            session_file=args.session_file,
            shot_id=args.shot,
            target_character_path=args.target_character,
            prompt_note=args.prompt or "",
            backend=args.backend,
            workflow_path=wf_path if args.backend == "comfy" else None,
        )
        print(json.dumps(bundle, indent=2))
        return 0

    plan = {
        "subcommand": "recast",
        "backend": args.backend,
        "source_video": str(args.source_video),
        "target_character": str(args.target_character),
        "probed_source_video": meta,
        "aspect_ratio": aspect_ratio,
        "resolution": f"{width}x{height}",
        "fps": fps,
        "duration_sec": dur_h3,
    }

    if args.backend == "api":
        manifest = build_recast_manifest(
            source_video_path=args.source_video,
            target_character_path=args.target_character,
            prompt_note=args.prompt or "",
            aspect_ratio=aspect_ratio,
            duration_sec=dur_h3,
            fps=fps,
            resolution_label=res_label,
        )
        shot = manifest["shots"][0]
        api_payload_preview = render_pipeline.build_payload(
            shot=shot,
            defaults=manifest["defaults"],
            model=args.model,
            schema=args.schema,
            first_frame_ref=None,
            last_frame_ref=None,
            extra_refs=[str(args.target_character)],
            video_refs=[str(args.source_video)],
        )
        manifest_path = args.out_manifest or args.output.with_suffix(".manifest.json")

        if args.dry_run:
            print(
                json.dumps(
                    {
                        "plan": plan,
                        "manifest_path": str(manifest_path),
                        "manifest": manifest,
                        "render_pipeline_payload_preview": api_payload_preview,
                    },
                    indent=2,
                )
            )
            return 0

        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Wrote Recast manifest -> {manifest_path}")
        if args.execute:
            proc = subprocess.run([sys.executable, str(SCRIPTS_DIR / "render_pipeline.py"), str(manifest_path)])
            return proc.returncode
        return 0

    return dispatch_comfy_motion(
        wf_path=wf_path,
        character_path=args.target_character,
        video_path=args.source_video,
        output_path=args.output,
        comfy_url=args.comfy_url,
        width=width,
        height=height,
        fps=fps,
        duration_sec=float(meta["duration_sec"] if meta else dur_h3),
        seed=args.seed,
        prompt_text=args.prompt or None,
        subject_coords=args.subject_coords,
        dry_run=args.dry_run,
        plan=plan,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Open Motion Control & Recast (Character Swap) CLI."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_drive = sub.add_parser("drive", help="Drive a static character hero plate with a motion performance video")
    p_drive.add_argument("--character", type=Path, required=True, help="Static character hero plate image")
    p_drive.add_argument("--motion-video", type=Path, required=True, help="Driving performance video clip")
    p_drive.add_argument(
        "--motion-type",
        choices=sorted(MOTION_TYPE_GUIDANCE.keys()),
        default="gesture",
        help="Performance motion category (default: gesture)",
    )
    p_drive.add_argument("--backend", choices=["api", "comfy"], default="api", help="Execution backend (default: api)")
    p_drive.add_argument("--prompt", default="", help="Optional scene/style guidance appended to prompt")
    p_drive.add_argument("--aspect-ratio", default=None, help="Override aspect ratio (e.g. 16:9, 9:16)")
    p_drive.add_argument("--duration", type=int, default=None, help="Override clip duration in seconds (4..15)")
    p_drive.add_argument("--fps", type=float, default=None, help="Target FPS (defaults to probed video FPS or 24)")
    p_drive.add_argument("--seed", type=int, default=42, help="Random seed for ComfyUI sampler (default: 42)")
    p_drive.add_argument("--model", default="minimax-h3", help="Model ID for API payload preview (default: minimax-h3)")
    p_drive.add_argument("--schema", choices=["openai", "nested"], default="openai", help="API payload schema")
    p_drive.add_argument("--output", "-o", type=Path, default=Path("renders/motion_drive.mp4"), help="Output MP4 path")
    p_drive.add_argument("--out-manifest", type=Path, default=None, help="Manifest JSON output path for --backend api")
    p_drive.add_argument("--comfy-url", default=None, help="Override COMFYUI_URL")
    p_drive.add_argument("--execute", action="store_true", help="Run render_pipeline.py immediately for --backend api")
    p_drive.add_argument("--dry-run", action="store_true", help="Print plan, probe summary, and patched JSON without network calls")
    p_drive.set_defaults(func=handle_drive)

    p_recast = sub.add_parser("recast", help="Swap the subject in a source video with a target character image")
    p_recast.add_argument("--source-video", type=Path, required=True, help="Source performance video clip")
    p_recast.add_argument("--target-character", type=Path, required=True, help="Target replacement character image")
    p_recast.add_argument("--backend", choices=["api", "comfy"], default="api", help="Execution backend (default: api)")
    p_recast.add_argument("--prompt", default="", help="Recast instruction (wardrobe, lighting, preservation notes)")
    p_recast.add_argument(
        "--subject-coords",
        default=None,
        help='SAM2 positive point JSON for ComfyUI (e.g. \'[{"x": 640, "y": 360}]\')',
    )
    p_recast.add_argument("--aspect-ratio", default=None, help="Override aspect ratio (e.g. 16:9, 9:16)")
    p_recast.add_argument("--duration", type=int, default=None, help="Override clip duration in seconds (4..15)")
    p_recast.add_argument("--fps", type=float, default=None, help="Target FPS (defaults to probed video FPS or 24)")
    p_recast.add_argument("--seed", type=int, default=42, help="Random seed for ComfyUI sampler (default: 42)")
    p_recast.add_argument("--model", default="minimax-h3", help="Model ID for API payload preview (default: minimax-h3)")
    p_recast.add_argument("--schema", choices=["openai", "nested"], default="openai", help="API payload schema")
    p_recast.add_argument("--output", "-o", type=Path, default=Path("renders/recast_swap.mp4"), help="Output MP4 path")
    p_recast.add_argument("--out-manifest", type=Path, default=None, help="Manifest JSON output path for --backend api")
    p_recast.add_argument("--comfy-url", default=None, help="Override COMFYUI_URL")
    p_recast.add_argument("--execute", action="store_true", help="Run render_pipeline.py immediately for --backend api")
    p_recast.add_argument(
        "--emit-editing-room-layer",
        action="store_true",
        help="Emit a drop-in swap_person add-layer command and JSON for scripts/editing_room.py",
    )
    p_recast.add_argument("--session-file", default="edit_session/edit_session.json", help="Session JSON path for --emit-editing-room-layer")
    p_recast.add_argument("--shot", default="shot_001", help="Target shot ID for --emit-editing-room-layer")
    p_recast.add_argument("--dry-run", action="store_true", help="Print plan, probe summary, and patched JSON without network calls")
    p_recast.set_defaults(func=handle_recast)

    return parser


def main(argv: list[str] | None = None) -> int:
    comfy_runner.load_dotenv(Path.cwd())
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
