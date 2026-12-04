#!/usr/bin/env python3
"""Vendor-neutral TTS narration generator for OpenAI-compatible /v1/audio/speech APIs."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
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
    """Build the /v1/audio/speech endpoint URL from TTS_API_BASE_URL."""
    base = base_url.rstrip("/")
    if base.endswith("/v1"):
        return f"{base}/audio/speech"
    return f"{base}/v1/audio/speech"


def http_post_audio(
    url: str,
    api_key: str,
    payload: dict,
    timeout: int = 180,
    max_retries: int = 5,
) -> bytes:
    """POST JSON payload to /v1/audio/speech and return raw audio bytes."""
    data = json.dumps(payload).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    for attempt in range(max_retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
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


def probe_duration(audio_path: Path) -> float | None:
    """Return audio duration in seconds via ffprobe, or None if unavailable."""
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        return None
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        return None
    try:
        return float(res.stdout.strip())
    except ValueError:
        return None


def infer_format(out_path: Path, explicit_format: str | None) -> str:
    """Determine response_format from --format or output file extension."""
    if explicit_format:
        return explicit_format.lower()
    ext = out_path.suffix.lstrip(".").lower()
    if ext in {"mp3", "opus", "aac", "flac", "wav", "pcm"}:
        return ext
    return "mp3"


def generate_one(
    *,
    text: str,
    out_path: Path,
    base_url: str,
    api_key: str,
    model: str,
    voice: str,
    speed: float,
    response_format: str,
    instructions: str | None = None,
    dry_run: bool = False,
    overwrite: bool = False,
    timeout: int = 180,
) -> dict:
    """Generate a single TTS audio file and return metadata including duration."""
    if out_path.exists() and not overwrite and not dry_run:
        dur = probe_duration(out_path)
        print(f"[skip] {out_path} already exists (duration={dur:.2f}s)" if dur is not None else f"[skip] {out_path} already exists")
        return {"output": str(out_path), "skipped": True, "duration_sec": dur}

    payload: dict = {
        "model": model,
        "input": text,
        "voice": voice,
        "response_format": response_format,
        "speed": speed,
    }
    if instructions:
        payload["instructions"] = instructions

    endpoint = resolve_endpoint(base_url)

    if dry_run:
        print(f"[dry-run] POST {endpoint}")
        print(json.dumps({"output": str(out_path), "payload": payload}, indent=2))
        return {"output": str(out_path), "dry_run": True, "payload": payload}

    if not api_key:
        raise RuntimeError("TTS_API_KEY is not set. Export TTS_API_KEY or add it to .env.")

    audio_bytes = http_post_audio(endpoint, api_key, payload, timeout=timeout)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(audio_bytes)

    dur = probe_duration(out_path)
    dur_str = f" duration={dur:.2f}s" if dur is not None else ""
    print(f"[ok] {out_path} ({len(audio_bytes)} bytes{dur_str})")
    return {"output": str(out_path), "bytes": len(audio_bytes), "duration_sec": dur}


def load_manifest(manifest_path: Path) -> list[dict]:
    """Load a batch TTS manifest JSON file (supports {'takes': [...]}, {'lines': [...]}, or top-level list)."""
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = data.get("takes") or data.get("lines") or data.get("items") or []
    else:
        raise ValueError(f"Unsupported manifest structure in {manifest_path}")
    if not isinstance(items, list) or not items:
        raise ValueError(f"No TTS entries found in {manifest_path}")
    return items


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate speech narration via any OpenAI-compatible POST /v1/audio/speech endpoint.",
    )
    parser.add_argument("--text", help="Narration text to synthesize.")
    parser.add_argument("--text-file", type=Path, help="Path to UTF-8 text file to synthesize.")
    parser.add_argument("--output", "-o", type=Path, help="Output audio path (e.g. takes/s01.mp3).")
    parser.add_argument("--tts-manifest", type=Path, help="Batch JSON manifest of narration takes.")
    parser.add_argument("--voice", help="Voice ID (overrides TTS_VOICE; default: alloy).")
    parser.add_argument("--model", help="TTS model ID (overrides TTS_MODEL; default: tts-1).")
    parser.add_argument("--speed", type=float, default=1.0, help="Speech speed multiplier (0.25-4.0, default: 1.0).")
    parser.add_argument("--format", dest="audio_format", help="Audio format (mp3, wav, opus, aac, flac, pcm).")
    parser.add_argument("--instructions", help="Optional speaking style instructions if supported by the endpoint.")
    parser.add_argument("--timeout", type=int, default=180, help="HTTP timeout in seconds (default: 180).")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing output files.")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved endpoint and payloads without network calls.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    load_dotenv(Path.cwd())

    base_url = os.environ.get("TTS_API_BASE_URL", "https://api.example.com/v1")
    api_key = os.environ.get("TTS_API_KEY", "")
    default_model = args.model or os.environ.get("TTS_MODEL", "tts-1")
    default_voice = args.voice or os.environ.get("TTS_VOICE", "alloy")

    if args.tts_manifest:
        entries = load_manifest(args.tts_manifest)
        base_dir = args.tts_manifest.parent
        results = []
        for idx, entry in enumerate(entries, start=1):
            if not isinstance(entry, dict):
                raise ValueError(f"Manifest entry #{idx} must be an object.")
            text = entry.get("text")
            if not text and entry.get("text_file"):
                text = (base_dir / entry["text_file"]).read_text(encoding="utf-8").strip()
            if not text:
                raise ValueError(f"Manifest entry #{idx} is missing 'text' or 'text_file'.")
            out_raw = entry.get("output") or entry.get("path")
            if not out_raw:
                raise ValueError(f"Manifest entry #{idx} is missing 'output'.")
            out_path = Path(out_raw)
            if not out_path.is_absolute():
                out_path = base_dir / out_path
            fmt = infer_format(out_path, entry.get("format") or args.audio_format)
            res = generate_one(
                text=text,
                out_path=out_path,
                base_url=base_url,
                api_key=api_key,
                model=entry.get("model") or default_model,
                voice=entry.get("voice") or default_voice,
                speed=float(entry.get("speed", args.speed)),
                response_format=fmt,
                instructions=entry.get("instructions") or args.instructions,
                dry_run=args.dry_run,
                overwrite=args.overwrite,
                timeout=args.timeout,
            )
            results.append(res)
        return 0

    text = args.text
    if args.text_file:
        text = args.text_file.read_text(encoding="utf-8").strip()
    if not text:
        print("Error: provide --text, --text-file, or --tts-manifest.", file=sys.stderr)
        return 2
    if not args.output:
        print("Error: --output is required in single-take mode.", file=sys.stderr)
        return 2

    fmt = infer_format(args.output, args.audio_format)
    generate_one(
        text=text,
        out_path=args.output,
        base_url=base_url,
        api_key=api_key,
        model=default_model,
        voice=default_voice,
        speed=args.speed,
        response_format=fmt,
        instructions=args.instructions,
        dry_run=args.dry_run,
        overwrite=args.overwrite,
        timeout=args.timeout,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
