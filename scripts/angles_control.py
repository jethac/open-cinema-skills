#!/usr/bin/env python3
"""Angles 2.0 CLI: deterministic 3D novel-view camera reprojection for open-cinema-skills.

Companion to the Studio UI Angles 2.0 3D gizmo. Compiles spherical camera coordinates
(azimuth, elevation, zoom, lens) or named cinematography presets into:
  1. A deterministic camera-reprojection prompt + structured 3D angle JSON
  2. Local ComfyUI novel-view execution (--backend comfy -> angles_novel_view.json via comfy_runner.py)
  3. Hosted/local OpenAI-compatible image edit execution (--backend api -> POST /v1/images/edits)
  4. Non-destructive Editing Room V2V layer commands (--emit-editing-room-layer)

Python 3.11+ stdlib only.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import mimetypes
import os
import shlex
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
DEFAULT_WORKFLOW = REPO_ROOT / "skills" / "comfy-postprod" / "workflows" / "angles_novel_view.json"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import comfy_runner  # noqa: E402

VALID_LENSES = ("18mm", "24mm", "35mm", "50mm", "85mm", "135mm")

LENS_OPTICS: dict[str, str] = {
    "18mm": "18mm ultra-wide cinema lens with expansive spatial depth and dramatic perspective convergence",
    "24mm": "24mm wide-angle cinema lens preserving environmental scale and crisp foreground-to-background separation",
    "35mm": "35mm classic cinema prime with natural spatial parallax and grounded environmental context",
    "50mm": "50mm standard prime lens with undistorted natural human perspective",
    "85mm": "85mm portrait telephoto prime with flattering facial compression and soft background falloff",
    "135mm": "135mm long telephoto lens with strong background compression and shallow depth of field",
}

PRESETS: dict[str, dict[str, Any]] = {
    "front": {"azimuth": 0.0, "elevation": 0.0, "zoom": 1.0, "lens": "50mm"},
    "three-quarter-left": {"azimuth": -45.0, "elevation": 10.0, "zoom": 1.2, "lens": "50mm"},
    "three-quarter-right": {"azimuth": 45.0, "elevation": 10.0, "zoom": 1.2, "lens": "50mm"},
    "profile-left": {"azimuth": -90.0, "elevation": 0.0, "zoom": 1.2, "lens": "85mm"},
    "profile-right": {"azimuth": 90.0, "elevation": 0.0, "zoom": 1.2, "lens": "85mm"},
    "over-shoulder": {"azimuth": -135.0, "elevation": 8.0, "zoom": 1.4, "lens": "50mm"},
    "high-isometric": {"azimuth": 45.0, "elevation": 40.0, "zoom": 0.9, "lens": "35mm"},
    "birds-eye": {"azimuth": 0.0, "elevation": 75.0, "zoom": 0.8, "lens": "24mm"},
    "low-hero": {"azimuth": 25.0, "elevation": -30.0, "zoom": 1.1, "lens": "24mm"},
    "rear": {"azimuth": 180.0, "elevation": 5.0, "zoom": 1.0, "lens": "35mm"},
}

DEFAULT_NEGATIVE_PROMPT = (
    "warped anatomy, duplicated limbs, melted face, changed outfit, altered lighting temperature, "
    "flat 2D sticker look, plastic skin, frame border artifacts"
)


def validate_camera_params(azimuth: float, elevation: float, zoom: float, lens: str) -> None:
    """Validate spherical camera bounds and lens selection."""
    if not (-180.0 <= azimuth <= 180.0):
        raise ValueError(f"--azimuth must be in [-180, 180], got {azimuth}")
    if not (-45.0 <= elevation <= 80.0):
        raise ValueError(f"--elevation must be in [-45, 80], got {elevation}")
    if not (0.5 <= zoom <= 3.0):
        raise ValueError(f"--zoom must be in [0.5, 3.0], got {zoom}")
    if lens not in VALID_LENSES:
        raise ValueError(f"--lens must be one of {', '.join(VALID_LENSES)}, got {lens!r}")


def describe_azimuth(az: float) -> str:
    """Map azimuth angle (-180..180 deg) to deterministic cinematography framing language."""
    if abs(az) <= 10.0:
        return f"front-on eye-line facing subject ({az:+.0f}° azimuth)"
    if 10.0 < az <= 65.0:
        return f"three-quarter camera-right orbit (+{az:g}° azimuth)"
    if 65.0 < az <= 115.0:
        return f"right profile lateral view (+{az:g}° azimuth)"
    if 115.0 < az < 165.0:
        return f"rear three-quarter over-the-right-shoulder orbit (+{az:g}° azimuth)"
    if -65.0 <= az < -10.0:
        return f"three-quarter camera-left orbit ({az:g}° azimuth)"
    if -115.0 <= az < -65.0:
        return f"left profile lateral view ({az:g}° azimuth)"
    if -165.0 < az < -115.0:
        return f"rear three-quarter over-the-left-shoulder orbit ({az:g}° azimuth)"
    return f"rear reverse view behind subject ({az:+g}° azimuth)"


def describe_elevation(el: float) -> str:
    """Map elevation angle (-45..80 deg) to deterministic vertical camera pitch language."""
    if el <= -20.0:
        return f"dramatic low worm's-eye hero angle looking upward ({el:g}° elevation)"
    if -20.0 < el < -5.0:
        return f"subtle low-angle upward tilt ({el:g}° elevation)"
    if -5.0 <= el <= 8.0:
        return f"eye-level horizontal plane ({el:+.0f}° elevation)"
    if 8.0 < el <= 28.0:
        return f"gentle elevated high-angle perspective (+{el:g}° elevation)"
    if 28.0 < el <= 55.0:
        return f"elevated three-quarter isometric crane angle (+{el:g}° elevation)"
    return f"steep overhead bird's-eye top-down angle (+{el:g}° elevation)"


def describe_zoom(zoom: float) -> str:
    """Map zoom factor (0.5..3.0x) to deterministic shot scale language."""
    if zoom < 0.75:
        return f"wide establishing pull-back ({zoom:.2f}x)"
    if zoom < 0.95:
        return f"wider environmental framing ({zoom:.2f}x)"
    if zoom <= 1.15:
        return f"matched neutral framing ({zoom:.2f}x)"
    if zoom <= 1.65:
        return f"closer medium close-up framing ({zoom:.2f}x)"
    if zoom <= 2.30:
        return f"tight close-up framing ({zoom:.2f}x)"
    return f"extreme detail close-up ({zoom:.2f}x)"


def compile_angle_spec(
    azimuth: float,
    elevation: float,
    zoom: float,
    lens: str,
    preset: str | None = None,
) -> dict[str, Any]:
    """Deterministically compile 3D camera parameters into prompt + structured angle JSON."""
    validate_camera_params(azimuth, elevation, zoom, lens)

    az_rad = math.radians(azimuth)
    el_rad = math.radians(elevation)
    cam_vec = {
        "x": round(math.cos(el_rad) * math.sin(az_rad), 4),
        "y": round(math.sin(el_rad), 4),
        "z": round(math.cos(el_rad) * math.cos(az_rad), 4),
    }

    az_phrase = describe_azimuth(azimuth)
    el_phrase = describe_elevation(elevation)
    zoom_phrase = describe_zoom(zoom)
    lens_phrase = LENS_OPTICS[lens]

    angle_prompt = (
        f"Camera reprojected to {az_phrase}, {el_phrase}, {zoom_phrase}, shot on {lens_phrase}. "
        "Strictly preserve subject facial identity, wardrobe details, pose continuity, prop geometry, "
        "and key-light direction with coherent 3D spatial parallax."
    )

    return {
        "preset": preset,
        "azimuth_deg": round(azimuth, 2),
        "elevation_deg": round(elevation, 2),
        "zoom": round(zoom, 2),
        "lens": lens,
        "camera_vector": cam_vec,
        "angle_prompt": angle_prompt,
        "negative_prompt": DEFAULT_NEGATIVE_PROMPT,
    }


def resolve_camera_params(args: argparse.Namespace) -> dict[str, Any]:
    """Resolve final (azimuth, elevation, zoom, lens) from --preset and explicit axis overrides."""
    base = dict(PRESETS[args.preset]) if args.preset else {
        "azimuth": 0.0,
        "elevation": 0.0,
        "zoom": 1.0,
        "lens": "50mm",
    }
    azimuth = float(args.azimuth) if args.azimuth is not None else float(base["azimuth"])
    elevation = float(args.elevation) if args.elevation is not None else float(base["elevation"])
    zoom = float(args.zoom) if args.zoom is not None else float(base["zoom"])
    lens = str(args.lens) if args.lens is not None else str(base["lens"])
    return compile_angle_spec(azimuth=azimuth, elevation=elevation, zoom=zoom, lens=lens, preset=args.preset)


def patch_angles_workflow(
    workflow_path: Path,
    angle_spec: dict[str, Any],
    input_image_name: str,
    output_prefix: str,
    seed: int,
    steps: int,
    cfg: float,
    denoise: float,
) -> dict[str, Any]:
    """Load, patch, and validate angles_novel_view.json with compiled angle parameters."""
    workflow = comfy_runner.load_workflow(workflow_path)

    # Patch placeholder tokens or resolved node fields cleanly
    for node in workflow.values():
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        for k, v in list(inputs.items()):
            if v == "__INPUT_IMAGE__":
                inputs[k] = input_image_name
            elif v == "__ANGLE_PROMPT__":
                inputs[k] = angle_spec["angle_prompt"]
            elif v == "__NEGATIVE_PROMPT__":
                inputs[k] = angle_spec["negative_prompt"]
            elif v == "__OUTPUT_PREFIX__":
                inputs[k] = output_prefix

    overrides = [
        f"16.seed={seed}",
        f"16.steps={steps}",
        f"16.cfg={cfg}",
        f"16.denoise={denoise}",
    ]
    comfy_runner.apply_overrides(workflow, overrides)
    comfy_runner.validate_workflow_graph(workflow)
    return workflow


def build_editing_room_command(
    session_file: str,
    shot_id: str,
    angle_spec: dict[str, Any],
    image_path: str | None,
) -> str:
    """Emit a ready-to-paste `editing_room.py add-layer ... --op change_angle` command."""
    cmd_parts = [
        "python",
        "scripts/editing_room.py",
        "add-layer",
        session_file,
        "--shot",
        shot_id,
        "--op",
        "change_angle",
        "--prompt",
        angle_spec["angle_prompt"],
    ]
    if image_path:
        cmd_parts.extend(["--ref", image_path])
    cmd_parts.extend(["--backend", "api"])
    return " ".join(shlex.quote(part) for part in cmd_parts)


def resolve_edits_endpoint(base_url: str) -> str:
    """Build the /v1/images/edits endpoint URL from IMAGE_API_BASE_URL."""
    base = base_url.rstrip("/")
    if base.endswith("/v1"):
        return f"{base}/images/edits"
    return f"{base}/v1/images/edits"


def post_image_edit_multipart(
    endpoint: str,
    api_key: str,
    model: str,
    image_path: Path,
    prompt: str,
    timeout: int = 180,
    max_retries: int = 4,
) -> dict[str, Any]:
    """POST multipart/form-data to OpenAI-compatible /v1/images/edits with backoff retries."""
    if not image_path.is_file():
        raise FileNotFoundError(f"Input plate image not found: {image_path}")

    boundary = f"----OpenCinemaAngles{uuid.uuid4().hex}"
    mime_type, _ = mimetypes.guess_type(image_path.name)
    if not mime_type:
        mime_type = "image/png"

    parts: list[bytes] = []

    def add_field(name: str, value: str) -> None:
        parts.append(f"--{boundary}\r\n".encode("utf-8"))
        parts.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        parts.append(f"{value}\r\n".encode("utf-8"))

    add_field("model", model)
    add_field("prompt", prompt)
    add_field("n", "1")
    add_field("response_format", "b64_json")

    parts.append(f"--{boundary}\r\n".encode("utf-8"))
    parts.append(
        f'Content-Disposition: form-data; name="image"; filename="{image_path.name}"\r\n'.encode("utf-8")
    )
    parts.append(f"Content-Type: {mime_type}\r\n\r\n".encode("utf-8"))
    parts.append(image_path.read_bytes())
    parts.append(b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))

    body = b"".join(parts)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Content-Length": str(len(body)),
    }

    for attempt in range(max_retries + 1):
        req = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            if exc.code in (429, 500, 502, 503, 504) and attempt < max_retries:
                wait_s = min(60, 2 ** attempt)
                print(f"[retry] HTTP {exc.code} from {endpoint}; retrying in {wait_s}s...", file=sys.stderr)
                time.sleep(wait_s)
                continue
            raise RuntimeError(f"POST {endpoint} failed with HTTP {exc.code}: {err_body}") from exc
        except urllib.error.URLError as exc:
            if attempt < max_retries:
                wait_s = min(60, 2 ** attempt)
                print(f"[retry] Network error ({exc.reason}); retrying in {wait_s}s...", file=sys.stderr)
                time.sleep(wait_s)
                continue
            raise RuntimeError(f"Failed calling {endpoint}: {exc.reason}") from exc

    raise RuntimeError(f"Exhausted retries calling {endpoint}")


def extract_edited_image_bytes(response: dict[str, Any], timeout: int) -> bytes:
    """Decode b64_json or fetch returned URL from /v1/images/edits response."""
    data_list = response.get("data")
    if not isinstance(data_list, list) or not data_list:
        raise RuntimeError(f"Unexpected /v1/images/edits response: {json.dumps(response)[:400]}")
    first = data_list[0]
    if first.get("b64_json"):
        return base64.b64decode(first["b64_json"])
    if first.get("url"):
        req = urllib.request.Request(first["url"], method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    raise RuntimeError(f"Image edit response missing b64_json/url: {json.dumps(first)[:400]}")


def run_comfy_backend(
    args: argparse.Namespace,
    angle_spec: dict[str, Any],
    workflow_path: Path,
    editing_room_cmd: str | None,
) -> int:
    """Dry-run or execute novel-view reprojection via ComfyUI and scripts/comfy_runner.py."""
    input_name = Path(args.image).name if args.image else "plate.png"
    out_prefix = Path(args.output).stem if args.output else "angles_novel_view"

    patched = patch_angles_workflow(
        workflow_path=workflow_path,
        angle_spec=angle_spec,
        input_image_name=input_name,
        output_prefix=out_prefix,
        seed=args.seed,
        steps=args.steps,
        cfg=args.cfg,
        denoise=args.denoise,
    )

    if args.dry_run:
        payload: dict[str, Any] = {
            "backend": "comfy",
            "workflow_path": str(workflow_path),
            "input_image": args.image,
            "output": args.output,
            "angle_spec": angle_spec,
            "workflow": patched,
        }
        if editing_room_cmd:
            payload["editing_room_command"] = editing_room_cmd
        print(json.dumps(payload, indent=2))
        return 0

    if not args.image:
        raise ValueError("--image is required for live --backend comfy execution.")
    in_path = Path(args.image).resolve()
    if not in_path.is_file():
        raise FileNotFoundError(f"Input plate image not found: {in_path}")
    if not args.output:
        raise ValueError("--output is required for live execution (or pass --dry-run).")

    with tempfile.TemporaryDirectory(prefix="angles_comfy_") as tmp_dir:
        patched_path = Path(tmp_dir) / "angles_novel_view_patched.json"
        patched_path.write_text(json.dumps(patched, indent=2), encoding="utf-8")

        cmd = [
            sys.executable,
            str(SCRIPTS_DIR / "comfy_runner.py"),
            "--workflow",
            str(patched_path),
            "--input",
            str(in_path),
            "--output",
            str(Path(args.output).resolve()),
            "--timeout",
            str(args.timeout),
        ]
        if args.url:
            cmd.extend(["--url", args.url])

        proc = subprocess.run(cmd)
        if proc.returncode != 0:
            return proc.returncode

    if editing_room_cmd:
        print(f"\nEditing Room layer command:\n{editing_room_cmd}")
    return 0


def run_api_backend(
    args: argparse.Namespace,
    angle_spec: dict[str, Any],
    editing_room_cmd: str | None,
) -> int:
    """Dry-run or execute novel-view reprojection via OpenAI-compatible /v1/images/edits."""
    base_url = os.environ.get("IMAGE_API_BASE_URL", "").strip()
    api_key = os.environ.get("IMAGE_API_KEY", "").strip()
    model = (os.environ.get("IMAGE_EDIT_MODEL") or os.environ.get("IMAGE_MODEL") or "").strip()

    if args.dry_run:
        eff_base = base_url or "https://api.example.com/v1"
        eff_model = model or "gpt-image-1"
        payload: dict[str, Any] = {
            "backend": "api",
            "endpoint": resolve_edits_endpoint(eff_base),
            "input_image": args.image,
            "output": args.output,
            "angle_spec": angle_spec,
            "multipart_fields": {
                "model": eff_model,
                "image": Path(args.image).name if args.image else "plate.png",
                "prompt": angle_spec["angle_prompt"],
                "n": 1,
                "response_format": "b64_json",
            },
        }
        if editing_room_cmd:
            payload["editing_room_command"] = editing_room_cmd
        print(json.dumps(payload, indent=2))
        return 0

    missing = [
        name
        for name, val in (
            ("IMAGE_API_BASE_URL", base_url),
            ("IMAGE_API_KEY", api_key),
            ("IMAGE_EDIT_MODEL / IMAGE_MODEL", model),
        )
        if not val or "example.com" in val or val == "your_image_api_key_here"
    ]
    if missing:
        raise RuntimeError(
            f"Missing or placeholder environment variable(s): {', '.join(missing)}. "
            "Set them in your environment or .env, or pass --dry-run."
        )

    if not args.image:
        raise ValueError("--image is required for live --backend api execution.")
    in_path = Path(args.image).resolve()
    if not args.output:
        raise ValueError("--output is required for live execution (or pass --dry-run).")

    endpoint = resolve_edits_endpoint(base_url)
    print(f"Reprojecting {in_path.name} via {endpoint} ({model}) ...")
    resp = post_image_edit_multipart(
        endpoint=endpoint,
        api_key=api_key,
        model=model,
        image_path=in_path,
        prompt=angle_spec["angle_prompt"],
        timeout=min(args.timeout, 300),
    )
    img_bytes = extract_edited_image_bytes(resp, timeout=min(args.timeout, 300))
    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(img_bytes)
    print(f"Saved novel-view render ({len(img_bytes)} bytes) -> {out_path}")

    if editing_room_cmd:
        print(f"\nEditing Room layer command:\n{editing_room_cmd}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Angles 2.0 CLI: deterministic 3D camera-reprojection compiler and runner."
    )
    parser.add_argument("--image", default=None, help="Input plate image path (e.g. plate.png).")
    parser.add_argument(
        "--azimuth",
        type=float,
        default=None,
        help="Horizontal camera orbit in degrees [-180..180] (0=front, +90=right profile, -90=left profile, 180=rear).",
    )
    parser.add_argument(
        "--elevation",
        type=float,
        default=None,
        help="Vertical camera pitch in degrees [-45..80] (-30=low hero, 0=eye-level, +40=high isometric, +75=bird's-eye).",
    )
    parser.add_argument(
        "--zoom",
        type=float,
        default=None,
        help="Shot scale / zoom multiplier [0.5..3.0] (1.0=neutral, <1=wider, >1=closer).",
    )
    parser.add_argument(
        "--lens",
        choices=VALID_LENSES,
        default=None,
        help="Virtual cinema lens focal length (18mm|24mm|35mm|50mm|85mm|135mm).",
    )
    parser.add_argument(
        "--preset",
        choices=tuple(PRESETS.keys()),
        default=None,
        help="Named cinematography camera preset (can be fine-tuned with --azimuth/--elevation/--zoom/--lens).",
    )
    parser.add_argument(
        "--backend",
        choices=("comfy", "api"),
        default="comfy",
        help="Execution backend: local ComfyUI (comfy) or /v1/images/edits (api). Default: comfy.",
    )
    parser.add_argument("--output", default=None, help="Output rendered image path (e.g. out.png).")
    parser.add_argument(
        "--emit-editing-room-layer",
        action="store_true",
        help="Emit a ready-to-paste `editing_room.py add-layer ... --op change_angle` command.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and print compiled angle JSON + backend payload without network calls.",
    )
    parser.add_argument(
        "--workflow",
        default=str(DEFAULT_WORKFLOW),
        help="Path to ComfyUI novel-view workflow JSON (default: skills/comfy-postprod/workflows/angles_novel_view.json).",
    )
    parser.add_argument("--url", default=None, help="ComfyUI server URL override (passed to comfy_runner.py).")
    parser.add_argument("--seed", type=int, default=42, help="Sampler seed for --backend comfy (default: 42).")
    parser.add_argument("--steps", type=int, default=24, help="Sampler steps for --backend comfy (default: 24).")
    parser.add_argument("--cfg", type=float, default=1.0, help="Sampler CFG for --backend comfy (default: 1.0).")
    parser.add_argument("--denoise", type=float, default=0.72, help="Sampler denoise for --backend comfy (default: 0.72).")
    parser.add_argument(
        "--session",
        default="edit_session/edit_session.json",
        help="Target edit_session.json path for --emit-editing-room-layer.",
    )
    parser.add_argument(
        "--shot",
        default="shot_001",
        help="Target shot ID for --emit-editing-room-layer (default: shot_001).",
    )
    parser.add_argument("--timeout", type=int, default=1800, help="Execution timeout in seconds (default: 1800).")
    return parser


def main(argv: list[str] | None = None) -> int:
    comfy_runner.load_dotenv(Path.cwd())
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        angle_spec = resolve_camera_params(args)
        editing_room_cmd = (
            build_editing_room_command(
                session_file=args.session,
                shot_id=args.shot,
                angle_spec=angle_spec,
                image_path=args.image,
            )
            if args.emit_editing_room_layer
            else None
        )

        # Allow `--emit-editing-room-layer` alone (no --output, no --dry-run) to emit command cleanly
        if args.emit_editing_room_layer and not args.dry_run and not args.output:
            print(json.dumps({"angle_spec": angle_spec, "editing_room_command": editing_room_cmd}, indent=2))
            print(f"\n{editing_room_cmd}")
            return 0

        if not args.dry_run and not args.image:
            raise ValueError("--image is required unless emitting a layer command or passing --dry-run.")

        if args.backend == "comfy":
            return run_comfy_backend(
                args=args,
                angle_spec=angle_spec,
                workflow_path=Path(args.workflow).resolve(),
                editing_room_cmd=editing_room_cmd,
            )
        return run_api_backend(args=args, angle_spec=angle_spec, editing_room_cmd=editing_room_cmd)

    except Exception as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
