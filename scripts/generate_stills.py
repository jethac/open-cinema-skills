#!/usr/bin/env python3
"""Vendor-neutral still/keyframe generator and thumbnail baker for OpenAI-compatible /v1/images/generations APIs."""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path


def load_dotenv(start_dir: Path) -> None:
    """Load environment variables from .env in start_dir or repo root if not already set."""
    for candidate in (start_dir / ".env", Path(__file__).resolve().parent.parent / ".env"):
        if candidate.exists():
            for line in candidate.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def resolve_endpoint(base_url: str) -> str:
    """Build the /v1/images/generations endpoint URL from IMAGE_API_BASE_URL."""
    base = base_url.rstrip("/")
    if base.endswith("/v1"):
        return f"{base}/images/generations"
    return f"{base}/v1/images/generations"


def http_post_json(
    url: str,
    api_key: str,
    payload: dict,
    timeout: int = 180,
    max_retries: int = 5,
) -> dict:
    """POST JSON payload to an OpenAI-compatible endpoint with exponential backoff on transient errors."""
    data = json.dumps(payload).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    for attempt in range(max_retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            if exc.code in (429, 500, 502, 503, 504) and attempt < max_retries:
                wait_s = min(60, 2 ** attempt)
                print(
                    f"[retry] HTTP {exc.code} from {url}; retrying in {wait_s}s...",
                    file=sys.stderr,
                )
                time.sleep(wait_s)
                continue
            raise RuntimeError(f"HTTP {exc.code} from {url}: {body}") from exc
        except urllib.error.URLError as exc:
            if attempt < max_retries:
                wait_s = min(60, 2 ** attempt)
                print(
                    f"[retry] Network error ({exc.reason}); retrying in {wait_s}s...",
                    file=sys.stderr,
                )
                time.sleep(wait_s)
                continue
            raise RuntimeError(f"Network error calling {url}: {exc.reason}") from exc

    raise RuntimeError(f"Exhausted retries calling {url}")


def download_bytes(url: str, timeout: int = 180) -> bytes:
    """Download raw image bytes from a returned image URL."""
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def require_ffmpeg() -> str:
    """Locate ffmpeg on PATH or raise a clear error."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("ffmpeg not found on PATH; install ffmpeg to normalize stills and bake thumbnails.")
    return ffmpeg_bin


def normalize_to_baseline_jpeg(raw_path: Path, out_path: Path) -> None:
    """Strip all EXIF/ICC/XMP metadata and transcode to clean baseline JPEG (SOF0 near start)."""
    ffmpeg_bin = require_ffmpeg()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(raw_path),
        "-map_metadata",
        "-1",
        "-c:v",
        "mjpeg",
        "-q:v",
        "2",
        "-pix_fmt",
        "yuvj420p",
        "-vf",
        "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg normalization failed for {out_path}: {res.stderr.strip()}")

    header = out_path.read_bytes()[:4096]
    if b"\xff\xc0" not in header:
        print(
            f"[warn] SOF0 baseline marker not found in first 4KB of {out_path}",
            file=sys.stderr,
        )


def escape_drawtext(text: str) -> str:
    """Escape text for ffmpeg drawtext, replacing ASCII single quotes with typographic apostrophe (\\u2019)."""
    text = text.replace("'", "\u2019")
    text = text.replace("\\", "\\\\")
    text = text.replace(":", "\\:")
    text = text.replace("%", "%%")
    return text


def build_drawtext_filter(
    title: str | None,
    subtitle: str | None,
    position: str = "lower-third",
    fontfile: str | None = None,
) -> str:
    """Build an ffmpeg filtergraph that bakes clean, legible title/subtitle text over a frame."""
    filters: list[str] = []
    font_opt = f":fontfile='{escape_drawtext(fontfile)}'" if fontfile else ""

    if position == "top":
        band_y = "0"
        title_y = "48"
        sub_y = "124"
    elif position == "center":
        band_y = "(ih-180)/2"
        title_y = "(h-120)/2"
        sub_y = "(h+20)/2"
    elif position == "bottom":
        band_y = "ih-160"
        title_y = "h-130"
        sub_y = "h-62"
    else:  # lower-third (default)
        band_y = "ih-210"
        title_y = "h-175"
        sub_y = "h-102"

    band_h = "180" if (title and subtitle) else "120"
    filters.append(f"drawbox=x=0:y={band_y}:w=iw:h={band_h}:color=black@0.52:t=fill")

    if title:
        escaped_title = escape_drawtext(title)
        filters.append(
            f"drawtext=text='{escaped_title}'{font_opt}"
            f":fontcolor=white:fontsize=56:x=(w-text_w)/2:y={title_y}"
            f":shadowcolor=black@0.85:shadowx=3:shadowy=3"
        )

    if subtitle:
        escaped_sub = escape_drawtext(subtitle)
        y_expr = sub_y if title else title_y
        filters.append(
            f"drawtext=text='{escaped_sub}'{font_opt}"
            f":fontcolor=white@0.92:fontsize=30:x=(w-text_w)/2:y={y_expr}"
            f":shadowcolor=black@0.85:shadowx=2:shadowy=2"
        )

    return ",".join(filters)


def bake_cover_variant(
    source_image: Path,
    cover_output: Path,
    title: str | None,
    subtitle: str | None,
    position: str = "lower-third",
    fontfile: str | None = None,
) -> None:
    """Render a clean baseline JPEG cover/thumbnail variant with baked ffmpeg drawtext."""
    ffmpeg_bin = require_ffmpeg()
    cover_output.parent.mkdir(parents=True, exist_ok=True)
    vf = build_drawtext_filter(title=title, subtitle=subtitle, position=position, fontfile=fontfile)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(source_image),
        "-vf",
        vf,
        "-map_metadata",
        "-1",
        "-c:v",
        "mjpeg",
        "-q:v",
        "2",
        "-pix_fmt",
        "yuvj420p",
        str(cover_output),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg drawtext failed for {cover_output}: {res.stderr.strip()}")


def default_cover_path(output_path: Path) -> Path:
    """Return <stem>_cover.jpg alongside output_path."""
    return output_path.with_name(f"{output_path.stem}_cover.jpg")


def extract_image_bytes(response: dict, timeout: int) -> bytes:
    """Extract raw image bytes from an OpenAI-compatible /v1/images/generations response."""
    data_list = response.get("data")
    if not isinstance(data_list, list) or not data_list:
        raise RuntimeError(f"Unexpected image API response (missing 'data'): {json.dumps(response)[:400]}")

    first = data_list[0]
    if "b64_json" in first and first["b64_json"]:
        return base64.b64decode(first["b64_json"])
    if "url" in first and first["url"]:
        return download_bytes(first["url"], timeout=timeout)

    raise RuntimeError(f"Image response entry has neither 'b64_json' nor 'url': {json.dumps(first)[:400]}")


def process_job(
    job: dict,
    endpoint: str,
    api_key: str,
    model: str,
    dry_run: bool,
    overwrite: bool,
    timeout: int,
    fontfile: str | None,
) -> None:
    """Execute or dry-run a single still generation job."""
    out_path = Path(job["output"])
    prompt = job["prompt"]
    size = job.get("size", "1920x1080")
    bake_title = job.get("bake_title")
    bake_subtitle = job.get("bake_subtitle")
    text_position = job.get("text_position", "lower-third")
    cover_out = Path(job["cover_output"]) if job.get("cover_output") else None
    if (bake_title or bake_subtitle) and cover_out is None:
        cover_out = default_cover_path(out_path)

    payload = {
        "model": model,
        "prompt": prompt,
        "size": size,
        "n": 1,
        "response_format": "b64_json",
    }

    if dry_run:
        record = {
            "id": job.get("id"),
            "endpoint": endpoint,
            "output": str(out_path),
            "payload": payload,
        }
        if cover_out is not None:
            record["cover_output"] = str(cover_out)
            record["drawtext_filter"] = build_drawtext_filter(
                title=bake_title,
                subtitle=bake_subtitle,
                position=text_position,
                fontfile=fontfile,
            )
        print(json.dumps(record, indent=2))
        return

    if out_path.exists() and not overwrite:
        print(f"[skip] {out_path} already exists (use --overwrite to regenerate)")
    else:
        print(f"[gen] {out_path} ({size}) via {model}...")
        resp = http_post_json(endpoint, api_key=api_key, payload=payload, timeout=timeout)
        raw_bytes = extract_image_bytes(resp, timeout=timeout)
        with tempfile.NamedTemporaryFile(suffix=".img", delete=False) as tmp:
            tmp_path = Path(tmp.name)
            tmp.write(raw_bytes)
        try:
            normalize_to_baseline_jpeg(tmp_path, out_path)
        finally:
            tmp_path.unlink(missing_ok=True)
        print(f"[ok] wrote clean baseline JPEG: {out_path}")

    if cover_out is not None and (bake_title or bake_subtitle):
        bake_cover_variant(
            source_image=out_path,
            cover_output=cover_out,
            title=bake_title,
            subtitle=bake_subtitle,
            position=text_position,
            fontfile=fontfile,
        )
        print(f"[ok] wrote cover variant: {cover_out}")


def load_jobs(args: argparse.Namespace) -> list[dict]:
    """Build normalized list of still jobs from single-prompt flags or a batch JSON manifest."""
    if args.stills_manifest:
        manifest_path = Path(args.stills_manifest).resolve()
        if not manifest_path.exists():
            raise FileNotFoundError(f"Manifest not found: {manifest_path}")
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        items = raw.get("stills", raw) if isinstance(raw, dict) else raw
        if not isinstance(items, list) or not items:
            raise ValueError("Stills manifest must be a non-empty list or an object with a 'stills' list.")

        base_dir = Path(args.base_dir).resolve() if args.base_dir else manifest_path.parent
        jobs: list[dict] = []
        for idx, item in enumerate(items, start=1):
            if not isinstance(item, dict) or not item.get("prompt") or not item.get("output"):
                raise ValueError(f"Manifest entry #{idx} must include 'prompt' and 'output'.")
            out = Path(item["output"])
            if not out.is_absolute():
                out = base_dir / out
            cover_raw = item.get("cover_output")
            cover_resolved = None
            if cover_raw:
                cover_p = Path(cover_raw)
                cover_resolved = str(cover_p if cover_p.is_absolute() else base_dir / cover_p)
            jobs.append(
                {
                    "id": item.get("id", f"still_{idx:02d}"),
                    "prompt": item["prompt"],
                    "output": str(out),
                    "size": item.get("size", args.size),
                    "bake_title": args.bake_title if args.bake_title is not None else item.get("bake_title", item.get("title")),
                    "bake_subtitle": (
                        args.bake_subtitle if args.bake_subtitle is not None else item.get("bake_subtitle", item.get("subtitle"))
                    ),
                    "text_position": item.get("text_position", args.text_position),
                    "cover_output": cover_resolved,
                }
            )
        return jobs

    if not args.prompt or not args.output:
        raise ValueError("Provide either --stills-manifest OR both --prompt and --output.")

    return [
        {
            "id": "single",
            "prompt": args.prompt,
            "output": args.output,
            "size": args.size,
            "bake_title": args.bake_title,
            "bake_subtitle": args.bake_subtitle,
            "text_position": args.text_position,
            "cover_output": args.cover_output,
        }
    ]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate clean baseline-JPEG keyframe stills via an OpenAI-compatible /v1/images/generations endpoint."
    )
    parser.add_argument("--prompt", help="Single-still text prompt.")
    parser.add_argument("--output", help="Output JPEG path for single-prompt mode.")
    parser.add_argument("--size", default="1920x1080", help="Target WxH image size (default: 1920x1080).")
    parser.add_argument("--stills-manifest", help="Path to JSON manifest for batch still generation.")
    parser.add_argument("--base-dir", help="Base directory for relative output paths in --stills-manifest.")
    parser.add_argument("--overwrite", action="store_true", help="Regenerate files even if output already exists.")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved payloads without making network calls.")
    parser.add_argument("--bake-title", help="Optional title text to bake onto a separate cover variant.")
    parser.add_argument("--bake-subtitle", help="Optional subtitle text to bake onto a separate cover variant.")
    parser.add_argument("--cover-output", help="Explicit path for the baked cover variant (default: <stem>_cover.jpg).")
    parser.add_argument(
        "--text-position",
        choices=("lower-third", "bottom", "top", "center"),
        default="lower-third",
        help="Vertical placement of baked thumbnail text (default: lower-third).",
    )
    parser.add_argument("--fontfile", help="Optional path to a .ttf/.otf font file for ffmpeg drawtext.")
    parser.add_argument("--timeout", type=int, default=180, help="HTTP request timeout in seconds (default: 180).")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    load_dotenv(Path.cwd())

    try:
        jobs = load_jobs(args)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    base_url = os.environ.get("IMAGE_API_BASE_URL", "").strip()
    api_key = os.environ.get("IMAGE_API_KEY", "").strip()
    model = os.environ.get("IMAGE_MODEL", "").strip()

    if args.dry_run:
        base_url = base_url or "https://api.example.com/v1"
        api_key = api_key or "sk-dry-run"
        model = model or "image-gen-1"
    else:
        missing = [
            name
            for name, val in (
                ("IMAGE_API_BASE_URL", base_url),
                ("IMAGE_API_KEY", api_key),
                ("IMAGE_MODEL", model),
            )
            if not val or "example.com" in val or val == "your_api_key_here"
        ]
        if missing:
            print(
                f"Error: Missing or placeholder environment variable(s): {', '.join(missing)}. "
                "Set them in your environment or .env, or pass --dry-run.",
                file=sys.stderr,
            )
            return 2

    endpoint = resolve_endpoint(base_url)

    for job in jobs:
        try:
            process_job(
                job=job,
                endpoint=endpoint,
                api_key=api_key,
                model=model,
                dry_run=args.dry_run,
                overwrite=args.overwrite if args.stills_manifest else True,
                timeout=args.timeout,
                fontfile=args.fontfile,
            )
        except Exception as exc:
            print(f"Error processing {job.get('output')}: {exc}", file=sys.stderr)
            return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
