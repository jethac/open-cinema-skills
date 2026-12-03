#!/usr/bin/env python3
"""Vendor-neutral, resumable async batch video renderer for OpenAI-compatible /v1/videos APIs."""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from validate_manifest import resolve_asset, validate_manifest


def load_dotenv(start_dir: Path) -> None:
    for candidate in (start_dir / ".env", Path(__file__).resolve().parent.parent / ".env"):
        if candidate.exists():
            for line in candidate.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def encode_multipart(fields: dict[str, str], files: list[tuple[str, Path]]) -> tuple[bytes, str]:
    boundary = f"----OpenCinemaBoundary{uuid.uuid4().hex}"
    body = bytearray()
    for name, value in fields.items():
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        body.extend(str(value).encode("utf-8"))
        body.extend(b"\r\n")
    for field_name, file_path in files:
        mime = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(
            f'Content-Disposition: form-data; name="{field_name}"; filename="{file_path.name}"\r\n'.encode()
        )
        body.extend(f"Content-Type: {mime}\r\n\r\n".encode())
        body.extend(file_path.read_bytes())
        body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())
    return bytes(body), f"multipart/form-data; boundary={boundary}"


def http_json(
    url: str,
    api_key: str,
    method: str = "GET",
    payload: dict | None = None,
    raw_body: bytes | None = None,
    content_type: str | None = None,
    timeout: int = 120,
) -> dict:
    headers = {"Authorization": f"Bearer {api_key}"}
    data = raw_body
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif content_type:
        headers["Content-Type"] = content_type

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} {method} {url}: {detail}") from e


def http_download(url: str, api_key: str, dest: Path, timeout: int = 300) -> None:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {api_key}"}, method="GET")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(req, timeout=timeout) as resp, dest.open("wb") as out:
        while True:
            chunk = resp.read(131072)
            if not chunk:
                break
            out.write(chunk)


def extract_last_frame(video_path: Path, out_image: Path) -> Path:
    out_image.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-sseof", "-0.1", "-i", str(video_path),
        "-vframes", "1", "-q:v", "2", str(out_image),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not out_image.exists():
        raise RuntimeError(f"Failed to extract last frame from {video_path}: {proc.stderr}")
    return out_image


def upload_file_cached(base_url: str, api_key: str, file_path: Path, state: dict) -> str:
    digest = sha256_file(file_path)
    cache = state.setdefault("uploaded_files", {})
    if digest in cache:
        return cache[digest]["file_id"]

    body, ctype = encode_multipart({"purpose": "video_reference"}, [("file", file_path)])
    res = http_json(f"{base_url}/files", api_key, method="POST", raw_body=body, content_type=ctype)
    file_id = res.get("id") or res.get("file_id") or res.get("url")
    if not file_id:
        raise RuntimeError(f"Upload returned no id/url: {res}")
    cache[digest] = {"file_id": file_id, "path": str(file_path), "uploaded_at": time.time()}
    return file_id


def build_payload(
    shot: dict,
    defaults: dict,
    model: str,
    schema: str,
    first_frame_ref: str | None,
    last_frame_ref: str | None,
    extra_refs: list[str],
) -> dict:
    dur = int(shot["duration_sec"])
    resolution = shot.get("resolution") or defaults.get("resolution", "768p")
    aspect_ratio = shot.get("aspect_ratio") or defaults.get("aspect_ratio", "16:9")

    if schema == "nested":
        inner: dict = {
            "prompt": shot["prompt"],
            "duration": dur,
            "resolution": resolution,
            "aspect_ratio": aspect_ratio,
        }
        if first_frame_ref:
            inner["first_frame_image"] = first_frame_ref
        if last_frame_ref:
            inner["last_frame_image"] = last_frame_ref
        if extra_refs:
            inner["image_urls"] = extra_refs
        return {"model": model, "input": inner}

    # Standard OpenAI-compatible flat /v1/videos payload
    payload: dict = {
        "model": model,
        "prompt": shot["prompt"],
        "seconds": str(dur),
        "duration": dur,
        "resolution": resolution,
        "aspect_ratio": aspect_ratio,
    }
    refs: list[dict[str, str]] = []
    if first_frame_ref:
        payload["input_reference"] = first_frame_ref
        refs.append({"role": "first_frame", "file_id": first_frame_ref})
    if last_frame_ref:
        payload["last_frame_reference"] = last_frame_ref
        refs.append({"role": "last_frame", "file_id": last_frame_ref})
    for r in extra_refs:
        refs.append({"role": "subject", "file_id": r})
    if refs:
        payload["references"] = refs
    return payload


def save_state(state_path: Path, state: dict) -> None:
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Render manifest video clips via OpenAI-compatible /v1/videos API.")
    parser.add_argument("manifest", type=Path, help="Path to manifest.json")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved API payloads without calling the network")
    parser.add_argument("--shots", type=str, default="", help="Comma-separated subset of shot IDs to render (e.g. s01,s02)")
    parser.add_argument("--force", action="store_true", help="Re-render clips even if already completed on disk")
    parser.add_argument("--poll-interval", type=int, default=8, help="Polling interval in seconds")
    parser.add_argument("--schema", choices=["openai", "nested"], default=None, help="Override request body layout")
    args = parser.parse_args()

    manifest_path = args.manifest.resolve()
    manifest_dir = manifest_path.parent
    load_dotenv(manifest_dir)

    ok, summary = validate_manifest(manifest_path, check_files=True)
    if not ok:
        print("Manifest failed validation. Fix errors before rendering:", file=sys.stderr)
        for e in summary["errors"]:
            print(f"  ERR: {e}", file=sys.stderr)
        return 1

    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    defaults = data.get("defaults", {})
    assets = data.get("assets", {})
    shots = data.get("shots", [])

    selected = {s.strip() for s in args.shots.split(",") if s.strip()} if args.shots else None
    base_url = os.environ.get("VIDEO_API_BASE_URL", "").rstrip("/")
    api_key = os.environ.get("VIDEO_API_KEY", "")
    model = os.environ.get("VIDEO_MODEL") or defaults.get("model", "minimax-h3")
    schema = args.schema or os.environ.get("VIDEO_API_SCHEMA", "openai")

    renders_dir = manifest_dir / "renders"
    clips_dir = renders_dir / "clips"
    chained_dir = renders_dir / "chained"
    state_path = renders_dir / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {"jobs": {}, "uploaded_files": {}}

    if not args.dry_run and (not base_url or not api_key):
        print(
            "Missing VIDEO_API_BASE_URL or VIDEO_API_KEY.\n"
            "Set both env vars (or .env) to render live clips, or pass --dry-run to inspect payloads.",
            file=sys.stderr,
        )
        return 2

    target_shots = [s for s in shots if s.get("category") != "title_card" and (selected is None or s["id"] in selected)]
    print(f"Pipeline ready: {len(target_shots)} video clip(s) | model={model} | schema={schema} | dry_run={args.dry_run}")

    for shot in target_shots:
        sid = shot["id"]
        out_mp4 = clips_dir / f"{sid}.mp4"

        if out_mp4.exists() and not args.force and not args.dry_run:
            print(f"[{sid}] SKIP (already rendered at {out_mp4})")
            continue

        # Resolve local reference paths
        first_path = resolve_asset(manifest_dir, assets, shot["first_frame"]) if shot.get("first_frame") else None
        last_path = resolve_asset(manifest_dir, assets, shot["last_frame"]) if shot.get("last_frame") else None
        extra_paths = [resolve_asset(manifest_dir, assets, r) for r in (shot.get("reference_images") or [])]

        if shot.get("chain_from"):
            prev_mp4 = clips_dir / f"{shot['chain_from']}.mp4"
            if args.dry_run:
                first_path = chained_dir / f"{sid}_from_{shot['chain_from']}.png"
            else:
                if not prev_mp4.exists():
                    raise RuntimeError(f"[{sid}] Cannot chain from '{shot['chain_from']}': {prev_mp4} missing.")
                first_path = extract_last_frame(prev_mp4, chained_dir / f"{sid}_from_{shot['chain_from']}.png")

        if args.dry_run:
            payload = build_payload(
                shot, defaults, model, schema,
                str(first_path) if first_path else None,
                str(last_path) if last_path else None,
                [str(p) for p in extra_paths],
            )
            print(
                f"[DRY-RUN {sid}] act={shot.get('act')} cat={shot['category']:9s} "
                f"dur={shot['duration_sec']:2d}s mode={shot['mode']:14s} "
                f"refs={len(extra_paths) + int(bool(first_path)) + int(bool(last_path))} "
                f"prompt_chars={len(payload.get('prompt') or payload.get('input', {}).get('prompt', ''))}"
            )
            continue

        first_ref = upload_file_cached(base_url, api_key, first_path, state) if first_path else None
        last_ref = upload_file_cached(base_url, api_key, last_path, state) if last_path else None
        extra_refs = [upload_file_cached(base_url, api_key, p, state) for p in extra_paths]
        save_state(state_path, state)

        payload = build_payload(shot, defaults, model, schema, first_ref, last_ref, extra_refs)
        print(f"[{sid}] Submitting POST {base_url}/videos ({shot['duration_sec']}s, {shot['category']}, {shot['mode']})...")
        job = http_json(f"{base_url}/videos", api_key, method="POST", payload=payload)
        video_id = job.get("id") or job.get("video_id")
        if not video_id:
            raise RuntimeError(f"[{sid}] API did not return a video job id: {job}")

        state["jobs"][sid] = {"video_id": video_id, "status": job.get("status", "queued"), "submitted_at": time.time()}
        save_state(state_path, state)

        # Poll until completed/failed
        while True:
            time.sleep(args.poll_interval)
            status_obj = http_json(f"{base_url}/videos/{video_id}", api_key, method="GET")
            st = (status_obj.get("status") or "").lower()
            state["jobs"][sid]["status"] = st
            save_state(state_path, state)
            print(f"  [{sid}] job={video_id} status={st}")
            if st in ("completed", "succeeded", "done"):
                download_url = status_obj.get("download_url") or status_obj.get("url") or f"{base_url}/videos/{video_id}/content"
                http_download(download_url, api_key, out_mp4)
                state["jobs"][sid]["output"] = str(out_mp4)
                save_state(state_path, state)
                print(f"  [{sid}] Saved {out_mp4}")
                break
            if st in ("failed", "cancelled", "error"):
                raise RuntimeError(f"[{sid}] Generation failed: {status_obj}")

    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
