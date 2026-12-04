#!/usr/bin/env python3
"""Vendor-neutral, resumable concurrent async batch renderer for OpenAI-compatible /v1/videos APIs."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import mimetypes
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from validate_manifest import resolve_asset, validate_manifest

STATE_LOCK = threading.Lock()
SUBMIT_LOCK = threading.Lock()
LAST_SUBMIT_TS = 0.0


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


def detect_purpose(path: Path) -> str:
    mime = (mimetypes.guess_type(path.name)[0] or "").lower()
    if mime.startswith("video/"):
        return "video"
    if mime.startswith("audio/"):
        return "audio"
    return "vision"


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
    max_retries: int = 8,
) -> dict:
    headers = {"Authorization": f"Bearer {api_key}"}
    data = raw_body
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    elif content_type:
        headers["Content-Type"] = content_type

    for attempt in range(max_retries + 1):
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")
            if e.code in (429, 502, 503, 504) and attempt < max_retries:
                wait_sec = 20
                retry_after = e.headers.get("Retry-After") if e.headers else None
                if retry_after and retry_after.isdigit():
                    wait_sec = max(5, int(retry_after) + 2)
                else:
                    import re
                    m = re.search(r"in\s+(\d+)\s+seconds?", detail, re.IGNORECASE)
                    if m:
                        wait_sec = max(5, int(m.group(1)) + 3)
                    else:
                        wait_sec = min(65, 15 * (attempt + 1))
                print(f"  [RETRY {e.code}] {method} {url} -> waiting {wait_sec}s (attempt {attempt + 1}/{max_retries})...", flush=True)
                time.sleep(wait_sec)
                continue
            raise RuntimeError(f"HTTP {e.code} {method} {url}: {detail}") from e
    raise RuntimeError(f"Exhausted retries for {method} {url}")


def http_download(url: str, api_key: str, dest: Path, timeout: int = 300) -> None:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {api_key}"}, method="GET")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_dest = dest.with_suffix(".tmp.mp4")
    with urllib.request.urlopen(req, timeout=timeout) as resp, tmp_dest.open("wb") as out:
        while True:
            chunk = resp.read(131072)
            if not chunk:
                break
            out.write(chunk)
    tmp_dest.replace(dest)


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


def save_state(state_path: Path, state: dict) -> None:
    with STATE_LOCK:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = state_path.with_suffix(".tmp.json")
        tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
        tmp.replace(state_path)


def normalize_reference_image(src: Path, cache_dir: Path) -> Path:
    """Strip bloated EXIF/ICC metadata into a clean baseline JPEG so strict header sniffers never fail."""
    if detect_purpose(src) != "vision":
        return src
    digest = sha256_file(src)[:12]
    out = cache_dir / f"{src.stem}_{digest}.jpg"
    if out.exists() and out.stat().st_size > 1000:
        return out
    cache_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-i", str(src),
        "-map_metadata", "-1",
        "-pix_fmt", "yuvj420p",
        "-q:v", "2",
        str(out),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not out.exists():
        return src
    return out


def upload_file_cached(
    base_url: str,
    api_key: str,
    file_path: Path,
    state: dict,
    state_path: Path,
) -> str:
    upload_path = normalize_reference_image(file_path, state_path.parent / "normalized_refs")
    digest = sha256_file(upload_path)
    with STATE_LOCK:
        cache = state.setdefault("uploaded_files", {})
        if digest in cache:
            return cache[digest]["file_id"]

    purpose = detect_purpose(upload_path)
    body, ctype = encode_multipart({"purpose": purpose}, [("file", upload_path)])
    res = http_json(f"{base_url}/files", api_key, method="POST", raw_body=body, content_type=ctype)
    file_id = res.get("id") or res.get("file_id") or res.get("url")
    if not file_id:
        raise RuntimeError(f"Upload returned no id/url: {res}")

    with STATE_LOCK:
        state.setdefault("uploaded_files", {})[digest] = {
            "file_id": file_id,
            "purpose": purpose,
            "path": str(upload_path),
            "source_path": str(file_path),
            "uploaded_at": time.time(),
        }
    save_state(state_path, state)
    return file_id


def build_payload(
    shot: dict,
    defaults: dict,
    model: str,
    schema: str,
    first_frame_ref: str | None,
    last_frame_ref: str | None,
    extra_refs: list[str],
    video_refs: list[str] | None = None,
    audio_refs: list[str] | None = None,
) -> dict:
    dur = int(shot["duration_sec"])
    mode = (shot.get("mode") or "t2va").lower()
    aspect_ratio = shot.get("aspect_ratio") or defaults.get("aspect_ratio", "16:9")

    if schema == "nested":
        inner: dict = {
            "prompt": shot["prompt"],
            "duration": dur,
            "resolution": shot.get("resolution") or defaults.get("resolution", "768p"),
            "aspect_ratio": aspect_ratio,
        }
        if first_frame_ref:
            inner["first_frame_image"] = first_frame_ref
        if last_frame_ref:
            inner["last_frame_image"] = last_frame_ref
        if extra_refs:
            inner["image_urls"] = extra_refs
        if video_refs:
            inner["video_urls"] = video_refs
        if audio_refs:
            inner["audio_urls"] = audio_refs
        return {"model": model, "input": inner}

    # Standard OpenAI-compatible /v1/videos payload.
    # Frame-anchored modes (i2va/fl2va/l2va) use `image_reference`;
    # multi-asset `full-reference` mode uses `references` (mutually exclusive).
    payload: dict = {
        "model": model,
        "prompt": shot["prompt"],
        "seconds": dur,
        "aspect_ratio": aspect_ratio,
    }

    if mode == "full-reference":
        ordered_imgs: list[str] = []
        if first_frame_ref:
            ordered_imgs.append(first_frame_ref)
        for r in extra_refs:
            if r not in ordered_imgs:
                ordered_imgs.append(r)
        if last_frame_ref and last_frame_ref not in ordered_imgs:
            ordered_imgs.append(last_frame_ref)
        refs: dict = {}
        if ordered_imgs:
            refs["images"] = [{"file_id": fid} for fid in ordered_imgs]
        if video_refs:
            refs["videos"] = [{"file_id": fid} for fid in video_refs]
        if audio_refs:
            refs["audio"] = [{"file_id": fid} for fid in audio_refs]
        if refs:
            payload["references"] = refs
    elif mode in ("i2va", "fl2va", "l2va"):
        img_refs: list[dict[str, str]] = []
        if first_frame_ref:
            img_refs.append({"file_id": first_frame_ref, "role": "first_frame"})
        if last_frame_ref:
            img_refs.append({"file_id": last_frame_ref, "role": "last_frame"})
        if img_refs:
            payload["image_reference"] = img_refs

    return payload


def render_one_shot(
    shot: dict,
    manifest_dir: Path,
    assets: dict[str, str],
    defaults: dict,
    model: str,
    schema: str,
    base_url: str,
    api_key: str,
    clips_dir: Path,
    chained_dir: Path,
    state: dict,
    state_path: Path,
    poll_interval: int,
    force: bool,
) -> tuple[str, str]:
    sid = shot["id"]
    out_mp4 = clips_dir / f"{sid}.mp4"
    if out_mp4.exists() and out_mp4.stat().st_size > 10_000 and not force:
        return sid, "skipped"

    first_path = resolve_asset(manifest_dir, assets, shot["first_frame"]) if shot.get("first_frame") else None
    last_path = resolve_asset(manifest_dir, assets, shot["last_frame"]) if shot.get("last_frame") else None
    extra_paths = [resolve_asset(manifest_dir, assets, r) for r in (shot.get("reference_images") or [])]
    video_paths = [resolve_asset(manifest_dir, assets, r) for r in (shot.get("reference_videos") or [])]
    audio_paths = [resolve_asset(manifest_dir, assets, r) for r in (shot.get("reference_audios") or [])]

    if shot.get("chain_from"):
        prev_mp4 = clips_dir / f"{shot['chain_from']}.mp4"
        if not prev_mp4.exists():
            raise RuntimeError(f"[{sid}] Cannot chain from '{shot['chain_from']}': {prev_mp4} missing.")
        first_path = extract_last_frame(prev_mp4, chained_dir / f"{sid}_from_{shot['chain_from']}.png")

    # Resume polling an already-submitted active job if present and not forced
    existing_job = None
    with STATE_LOCK:
        j = state.get("jobs", {}).get(sid)
        if j and not force and j.get("video_id") and (j.get("status") or "").lower() not in ("failed", "cancelled", "error"):
            existing_job = j["video_id"]

    if existing_job:
        video_id = existing_job
        print(f"[{sid}] Resuming job {video_id}...", flush=True)
    else:
        first_ref = upload_file_cached(base_url, api_key, first_path, state, state_path) if first_path else None
        last_ref = upload_file_cached(base_url, api_key, last_path, state, state_path) if last_path else None
        extra_refs = [upload_file_cached(base_url, api_key, p, state, state_path) for p in extra_paths]
        video_refs = [upload_file_cached(base_url, api_key, p, state, state_path) for p in video_paths]
        audio_refs = [upload_file_cached(base_url, api_key, p, state, state_path) for p in audio_paths]

        payload = build_payload(
            shot, defaults, model, schema, first_ref, last_ref, extra_refs,
            video_refs=video_refs, audio_refs=audio_refs,
        )
        print(
            f"[{sid}] Submitting POST {base_url}/videos "
            f"(model={model}, {shot['duration_sec']}s, {shot['category']}, {shot['mode']})...",
            flush=True,
        )
        job = http_json(f"{base_url}/videos", api_key, method="POST", payload=payload)
        video_id = job.get("id") or job.get("video_id")
        if not video_id:
            raise RuntimeError(f"[{sid}] API did not return a video job id: {job}")

        with STATE_LOCK:
            state.setdefault("jobs", {})[sid] = {
                "video_id": video_id,
                "model": model,
                "status": job.get("status", "queued"),
                "submitted_at": time.time(),
            }
        save_state(state_path, state)

    started = time.time()
    while True:
        time.sleep(poll_interval)
        status_obj = http_json(f"{base_url}/videos/{video_id}", api_key, method="GET")
        st = (status_obj.get("status") or "").lower()
        elapsed = int(time.time() - started)
        with STATE_LOCK:
            state.setdefault("jobs", {}).setdefault(sid, {})["status"] = st
        save_state(state_path, state)
        print(f"  [{sid}] job={video_id} status={st} ({elapsed}s)", flush=True)

        if st in ("completed", "succeeded", "done"):
            download_url = status_obj.get("download_url") or status_obj.get("url") or f"{base_url}/videos/{video_id}/content"
            http_download(download_url, api_key, out_mp4)
            with STATE_LOCK:
                state["jobs"][sid]["output"] = str(out_mp4)
                state["jobs"][sid]["completed_at"] = time.time()
            save_state(state_path, state)
            print(f"  [{sid}] Saved {out_mp4} ({out_mp4.stat().st_size:,} bytes)", flush=True)
            return sid, "completed"
        if st in ("failed", "cancelled", "error"):
            raise RuntimeError(f"[{sid}] Generation failed: {status_obj}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Render manifest video clips via OpenAI-compatible /v1/videos API.")
    parser.add_argument("manifest", type=Path, help="Path to manifest.json")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved API payloads without calling the network")
    parser.add_argument("--shots", type=str, default="", help="Comma-separated subset of shot IDs to render (e.g. s01,s02)")
    parser.add_argument("--model", type=str, default="", help="Override VIDEO_MODEL / manifest model ID")
    parser.add_argument("--concurrency", type=int, default=2, help="Max parallel video generation jobs (default: 2)")
    parser.add_argument("--force", action="store_true", help="Re-render clips even if already completed on disk")
    parser.add_argument("--poll-interval", type=int, default=10, help="Polling interval in seconds")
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
    model = args.model or os.environ.get("VIDEO_MODEL") or defaults.get("model", "minimax-h3")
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
    print(
        f"Pipeline ready: {len(target_shots)} video clip(s) | model={model} | schema={schema} "
        f"| concurrency={args.concurrency} | dry_run={args.dry_run}",
        flush=True,
    )

    if args.dry_run:
        for shot in target_shots:
            sid = shot["id"]
            first_path = resolve_asset(manifest_dir, assets, shot["first_frame"]) if shot.get("first_frame") else None
            last_path = resolve_asset(manifest_dir, assets, shot["last_frame"]) if shot.get("last_frame") else None
            extra_paths = [resolve_asset(manifest_dir, assets, r) for r in (shot.get("reference_images") or [])]
            video_paths = [resolve_asset(manifest_dir, assets, r) for r in (shot.get("reference_videos") or [])]
            audio_paths = [resolve_asset(manifest_dir, assets, r) for r in (shot.get("reference_audios") or [])]
            payload = build_payload(
                shot, defaults, model, schema,
                str(first_path) if first_path else None,
                str(last_path) if last_path else None,
                [str(p) for p in extra_paths],
                video_refs=[str(p) for p in video_paths],
                audio_refs=[str(p) for p in audio_paths],
            )
            cond = "image_reference" if "image_reference" in payload else ("references" if "references" in payload else "text_only")
            print(
                f"[DRY-RUN {sid}] act={shot.get('act')} cat={shot['category']:9s} "
                f"dur={shot['duration_sec']:2d}s mode={shot['mode']:14s} cond={cond:15s} "
                f"vid_refs={len(video_paths)} aud_refs={len(audio_paths)}"
            )
        print("Done.")
        return 0

    # Pre-upload unique local assets once sequentially to avoid duplicate concurrent uploads
    unique_paths: set[Path] = set()
    for shot in target_shots:
        if shot.get("first_frame"):
            unique_paths.add(resolve_asset(manifest_dir, assets, shot["first_frame"]))
        if shot.get("last_frame"):
            unique_paths.add(resolve_asset(manifest_dir, assets, shot["last_frame"]))
        for r in shot.get("reference_images") or []:
            unique_paths.add(resolve_asset(manifest_dir, assets, r))
        for r in shot.get("reference_videos") or []:
            unique_paths.add(resolve_asset(manifest_dir, assets, r))
        for r in shot.get("reference_audios") or []:
            unique_paths.add(resolve_asset(manifest_dir, assets, r))
    for p in sorted(unique_paths):
        fid = upload_file_cached(base_url, api_key, p, state, state_path)
        print(f"[UPLOAD] {p.name} -> {fid}", flush=True)

    # Split non-chained vs chained shots
    independent = [s for s in target_shots if not s.get("chain_from")]
    chained = [s for s in target_shots if s.get("chain_from")]

    failures: list[tuple[str, str]] = []
    if independent:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as pool:
            futs = {
                pool.submit(
                    render_one_shot,
                    shot, manifest_dir, assets, defaults, model, schema,
                    base_url, api_key, clips_dir, chained_dir,
                    state, state_path, args.poll_interval, args.force,
                ): shot["id"]
                for shot in independent
            }
            for fut in concurrent.futures.as_completed(futs):
                sid = futs[fut]
                try:
                    _, outcome = fut.result()
                    print(f"[RESULT {sid}] {outcome}", flush=True)
                except Exception as exc:
                    print(f"[ERROR {sid}] {exc}", file=sys.stderr, flush=True)
                    failures.append((sid, str(exc)))

    for shot in chained:
        sid = shot["id"]
        try:
            _, outcome = render_one_shot(
                shot, manifest_dir, assets, defaults, model, schema,
                base_url, api_key, clips_dir, chained_dir,
                state, state_path, args.poll_interval, args.force,
            )
            print(f"[RESULT {sid}] {outcome}", flush=True)
        except Exception as exc:
            print(f"[ERROR {sid}] {exc}", file=sys.stderr, flush=True)
            failures.append((sid, str(exc)))

    if failures:
        print(f"\nFinished with {len(failures)} failure(s):", file=sys.stderr)
        for sid, msg in failures:
            print(f"  {sid}: {msg}", file=sys.stderr)
        return 1

    print("\nAll requested clips completed cleanly.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
