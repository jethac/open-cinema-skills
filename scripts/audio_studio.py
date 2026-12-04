#!/usr/bin/env python3
"""Local Voice Cloning, Video-to-SFX Foley & Multi-Stem Audio Mixing CLI (Python 3.11+ stdlib).

Subcommands:
  - clone-voice : Zero-shot voice cloning via ComfyUI (F5-TTS) or OpenAI-compatible /v1/audio/speech.
  - foley       : Video-to-synced-SFX foley generation via ComfyUI (MMAudio).
  - mix-stems   : Broadcast-loudness stem normalization, dialogue-driven music ducking, and NLE manifest export.
"""

from __future__ import annotations

import argparse
import copy
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
WORKFLOWS_DIR = REPO_ROOT / "skills" / "audio-sound-design" / "workflows"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import comfy_runner  # noqa: E402
import generate_tts  # noqa: E402

AUDIO_EXTS = {".wav", ".flac", ".mp3", ".ogg", ".aac", ".m4a", ".opus"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi"}

IDEAL_REF_MIN_SEC = 10.0
IDEAL_REF_MAX_SEC = 30.0
WARN_REF_MIN_SEC = 5.0
WARN_REF_MAX_SEC = 60.0
MIN_RECOMMENDED_SR = 16000


def require_binary(name: str) -> str:
    """Locate a required CLI executable on PATH."""
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f"Required executable '{name}' was not found on PATH.")
    return found


def parse_fps_fraction(raw: str | None) -> float:
    """Parse an ffprobe r_frame_rate/avg_frame_rate string like '24000/1001' into float."""
    if not raw:
        return 24.0
    text = raw.strip()
    if "/" in text:
        num_s, den_s = text.split("/", 1)
        try:
            num = float(num_s)
            den = float(den_s)
            if den > 0:
                return round(num / den, 4)
        except ValueError:
            return 24.0
    try:
        val = float(text)
        return round(val, 4) if val > 0 else 24.0
    except ValueError:
        return 24.0


def run_ffprobe_json(media_path: Path) -> dict[str, Any]:
    """Run ffprobe and return parsed JSON streams + format metadata."""
    ffprobe_bin = require_binary("ffprobe")
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(media_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {media_path}: {res.stderr.strip()}")
    return json.loads(res.stdout)


def probe_audio(audio_path: Path) -> dict[str, Any]:
    """Inspect duration, sample rate, channels, and codec of an audio file via ffprobe."""
    info = run_ffprobe_json(audio_path)
    streams = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    fmt = info.get("format", {})
    if not streams:
        raise ValueError(f"No audio stream found in {audio_path}")
    stream = streams[0]
    duration_raw = stream.get("duration") or fmt.get("duration") or 0.0
    return {
        "duration_sec": round(float(duration_raw), 3),
        "sample_rate": int(stream.get("sample_rate") or 0),
        "channels": int(stream.get("channels") or 0),
        "codec_name": str(stream.get("codec_name") or "unknown"),
    }


def probe_video(video_path: Path) -> dict[str, Any]:
    """Inspect duration, FPS, width, and height of a video file via ffprobe."""
    info = run_ffprobe_json(video_path)
    streams = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    fmt = info.get("format", {})
    if not streams:
        raise ValueError(f"No video stream found in {video_path}")
    stream = streams[0]
    duration_raw = stream.get("duration") or fmt.get("duration") or 0.0
    fps = parse_fps_fraction(stream.get("avg_frame_rate") or stream.get("r_frame_rate"))
    return {
        "duration_sec": round(float(duration_raw), 3),
        "fps": fps,
        "width": int(stream.get("width") or 0),
        "height": int(stream.get("height") or 0),
        "codec_name": str(stream.get("codec_name") or "unknown"),
    }


def measure_loudness(audio_path: Path) -> dict[str, float | None]:
    """Measure integrated LUFS, LRA, and true peak (dBTP) using ffmpeg ebur128 filter."""
    ffmpeg_bin = require_binary("ffmpeg")
    cmd = [
        ffmpeg_bin,
        "-nostdin",
        "-i",
        str(audio_path),
        "-af",
        "ebur128=peak=true",
        "-f",
        "null",
        os.devnull,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg ebur128 failed for {audio_path}: {res.stderr.strip()}")

    stderr = res.stderr
    summary_idx = stderr.rfind("Summary:")
    tail = stderr[summary_idx:] if summary_idx != -1 else stderr

    def extract_float(pattern: str) -> float | None:
        match = re.search(pattern, tail)
        if not match:
            return None
        try:
            return round(float(match.group(1)), 2)
        except ValueError:
            return None

    return {
        "integrated_lufs": extract_float(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS"),
        "lra_lu": extract_float(r"LRA:\s*(-?\d+(?:\.\d+)?)\s*LU"),
        "true_peak_dbtp": extract_float(r"Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS"),
    }


def inspect_ref_audio_warnings(meta: dict[str, Any]) -> list[str]:
    """Validate reference audio duration/sample-rate against voice cloning recommendations."""
    warnings: list[str] = []
    dur = float(meta.get("duration_sec") or 0.0)
    sr = int(meta.get("sample_rate") or 0)
    if dur < WARN_REF_MIN_SEC:
        warnings.append(
            f"Reference audio duration is {dur:.2f}s (< {WARN_REF_MIN_SEC:.0f}s); "
            f"voice timbre may drift. Ideal length is {IDEAL_REF_MIN_SEC:.0f}-{IDEAL_REF_MAX_SEC:.0f}s dry speech."
        )
    elif dur > WARN_REF_MAX_SEC:
        warnings.append(
            f"Reference audio duration is {dur:.2f}s (> {WARN_REF_MAX_SEC:.0f}s); "
            f"consider trimming to {IDEAL_REF_MIN_SEC:.0f}-{IDEAL_REF_MAX_SEC:.0f}s of clean speech."
        )
    if 0 < sr < MIN_RECOMMENDED_SR:
        warnings.append(
            f"Reference audio sample rate is {sr} Hz (< {MIN_RECOMMENDED_SR} Hz); "
            "24-48 kHz clean recording is recommended."
        )
    return warnings


def replace_workflow_tokens(workflow: dict[str, Any], replacements: dict[str, str]) -> dict[str, Any]:
    """Return a deep copy of a ComfyUI API workflow with string placeholder tokens replaced."""
    patched = copy.deepcopy(workflow)
    for node in patched.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        for key, val in list(inputs.items()):
            if isinstance(val, str):
                updated = val
                for token, repl in replacements.items():
                    if token in updated:
                        updated = updated.replace(token, repl)
                inputs[key] = updated
    return patched


def patch_f5_workflow(
    workflow: dict[str, Any],
    *,
    ref_audio_ref: str,
    ref_text: str,
    target_text: str,
    output_prefix: str,
    speed: float,
    seed: int,
) -> dict[str, Any]:
    """Patch f5_tts_voice_clone.json inputs and validate graph structure."""
    patched = replace_workflow_tokens(
        workflow,
        {
            "__REF_AUDIO__": ref_audio_ref,
            "__REF_TEXT__": ref_text,
            "__TARGET_TEXT__": target_text,
            "__OUTPUT_PREFIX__": output_prefix,
        },
    )
    for node in patched.values():
        if not isinstance(node, dict):
            continue
        if node.get("class_type") == "F5TTSAudio":
            inputs = node.setdefault("inputs", {})
            inputs["speed"] = float(speed)
            inputs["seed"] = int(seed)
    comfy_runner.validate_workflow_graph(patched)
    return patched


def patch_mmaudio_workflow(
    workflow: dict[str, Any],
    *,
    video_ref: str,
    prompt: str,
    negative_prompt: str,
    output_prefix: str,
    duration_sec: float,
    fps: float,
    steps: int,
    cfg: float,
    seed: int,
) -> dict[str, Any]:
    """Patch mmaudio_video_foley.json inputs and validate graph structure."""
    patched = replace_workflow_tokens(
        workflow,
        {
            "__INPUT_VIDEO__": video_ref,
            "__FOLEY_PROMPT__": prompt,
            "__NEGATIVE_PROMPT__": negative_prompt,
            "__OUTPUT_PREFIX__": output_prefix,
        },
    )
    for node in patched.values():
        if not isinstance(node, dict):
            continue
        ctype = node.get("class_type", "")
        inputs = node.setdefault("inputs", {})
        if ctype == "MMAudioSampler":
            inputs["duration"] = round(float(duration_sec), 3)
            inputs["steps"] = int(steps)
            inputs["cfg"] = float(cfg)
            inputs["seed"] = int(seed)
        elif ctype == "VHS_VideoCombine":
            inputs["frame_rate"] = float(fps)
    comfy_runner.validate_workflow_graph(patched)
    return patched


def collect_comfy_media_outputs(history_entry: dict[str, Any]) -> list[dict[str, str]]:
    """Extract audio, video, gif, and image outputs from a ComfyUI history entry."""
    outputs = history_entry.get("outputs") or {}
    collected: list[dict[str, str]] = []
    for _nid, node_out in outputs.items():
        if not isinstance(node_out, dict):
            continue
        for media_key in ("audio", "videos", "gifs", "images"):
            items = node_out.get(media_key)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and item.get("filename"):
                        collected.append(
                            {
                                "media_key": media_key,
                                "filename": str(item["filename"]),
                                "subfolder": str(item.get("subfolder") or ""),
                                "type": str(item.get("type") or "output"),
                            }
                        )
    return collected


def wait_for_comfy_outputs(
    base_url: str,
    prompt_id: str,
    poll_interval: float = 2.0,
    timeout_sec: int = 1800,
) -> list[dict[str, str]]:
    """Poll ComfyUI /history/{prompt_id} until audio/video outputs are available."""
    deadline = time.monotonic() + timeout_sec
    history_url = f"{base_url}/history/{urllib.parse.quote(prompt_id)}"
    while time.monotonic() < deadline:
        history = comfy_runner.http_get_json(history_url, timeout=30)
        entry = history.get(prompt_id) if isinstance(history, dict) else None
        if isinstance(entry, dict):
            status = entry.get("status") or {}
            if str(status.get("status_str") or "") == "error":
                raise RuntimeError(
                    f"ComfyUI execution failed for prompt_id={prompt_id}: {json.dumps(status, indent=2)}"
                )
            files = collect_comfy_media_outputs(entry)
            if files or status.get("completed") is True:
                if not files:
                    raise RuntimeError(f"ComfyUI prompt {prompt_id} completed with no downloadable outputs.")
                return files
        time.sleep(poll_interval)
    raise TimeoutError(f"Timed out after {timeout_sec}s waiting for ComfyUI prompt_id={prompt_id}.")


def upload_to_comfy(base_url: str, local_path: Path) -> str:
    """Upload an audio/video file to ComfyUI and return the workflow input reference."""
    resp = comfy_runner.http_upload_multipart(base_url, local_path.resolve())
    name = str(resp.get("name") or local_path.name)
    subfolder = str(resp.get("subfolder") or "")
    return f"{subfolder}/{name}" if subfolder else name


def transcode_if_needed(src_path: Path, dest_path: Path) -> None:
    """Copy or transcode media via ffmpeg if container extension differs."""
    if src_path.suffix.lower() == dest_path.suffix.lower():
        if src_path != dest_path:
            dest_path.write_bytes(src_path.read_bytes())
        return
    ffmpeg_bin = require_binary("ffmpeg")
    cmd = [ffmpeg_bin, "-y", "-nostdin", "-i", str(src_path)]
    if dest_path.suffix.lower() == ".wav":
        cmd.extend(["-ar", "48000", "-ac", "2", "-c:a", "pcm_s24le"])
    cmd.append(str(dest_path))
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg transcode failed ({src_path} -> {dest_path}): {res.stderr.strip()}")


def http_post_voice_clone_multipart(
    url: str,
    api_key: str,
    ref_audio_path: Path,
    fields: dict[str, Any],
    timeout: int = 180,
) -> bytes:
    """Send multipart/form-data voice clone request with file upload + voice_reference metadata."""
    boundary = f"----OpenCinemaAudioBoundary{uuid.uuid4().hex}"
    mime_type, _ = mimetypes.guess_type(ref_audio_path.name)
    if not mime_type:
        mime_type = "audio/wav"

    parts: list[bytes] = []
    for key, value in fields.items():
        if value is None:
            continue
        str_val = json.dumps(value) if isinstance(value, (dict, list)) else str(value)
        parts.append(f"--{boundary}\r\n".encode("utf-8"))
        parts.append(f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode("utf-8"))
        parts.append(f"{str_val}\r\n".encode("utf-8"))

    file_bytes = ref_audio_path.read_bytes()
    parts.append(f"--{boundary}\r\n".encode("utf-8"))
    parts.append(
        f'Content-Disposition: form-data; name="voice_reference_file"; filename="{ref_audio_path.name}"\r\n'.encode(
            "utf-8"
        )
    )
    parts.append(f"Content-Type: {mime_type}\r\n\r\n".encode("utf-8"))
    parts.append(file_bytes)
    parts.append(b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))

    body = b"".join(parts)
    headers = {
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Content-Length": str(len(body)),
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"POST {url} failed with HTTP {exc.code}: {err_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to reach TTS endpoint {url}: {exc.reason}") from exc


def handle_clone_voice(args: argparse.Namespace) -> int:
    """Execute or dry-run the clone-voice subcommand."""
    text = (args.text or "").strip()
    if args.text_file:
        if not args.text_file.is_file():
            raise FileNotFoundError(f"Text file not found: {args.text_file}")
        text = args.text_file.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError("Provide --text or --text-file for target speech synthesis.")

    ref_meta: dict[str, Any] | None = None
    warnings: list[str] = []
    if args.ref_audio.is_file() and shutil.which("ffprobe"):
        ref_meta = probe_audio(args.ref_audio)
        warnings.extend(inspect_ref_audio_warnings(ref_meta))
    elif not args.dry_run:
        raise FileNotFoundError(f"Reference audio file not found: {args.ref_audio}")
    else:
        warnings.append(
            f"Reference audio '{args.ref_audio}' not found on disk during --dry-run; skipped ffprobe inspection."
        )

    if not args.ref_text.strip():
        warnings.append("Empty --ref-text; F5-TTS will fall back to automatic ASR transcription if supported.")

    for w in warnings:
        print(f"[warn] {w}", file=sys.stderr)

    if args.backend == "api":
        base_url = args.api_base_url or os.environ.get("TTS_API_BASE_URL", "https://api.example.com/v1")
        api_key = os.environ.get("TTS_API_KEY", "")
        endpoint = generate_tts.resolve_endpoint(base_url)
        model = args.model or os.environ.get("TTS_MODEL", "tts-1-clone")
        resp_format = generate_tts.infer_format(args.output, None)

        voice_reference_meta = {
            "filename": args.ref_audio.name,
            "ref_text": args.ref_text,
            "duration_sec": ref_meta.get("duration_sec") if ref_meta else None,
            "sample_rate": ref_meta.get("sample_rate") if ref_meta else None,
        }
        payload_fields = {
            "model": model,
            "input": text,
            "voice": "clone",
            "response_format": resp_format,
            "speed": args.speed,
            "seed": args.seed,
            "voice_reference": voice_reference_meta,
        }

        if args.dry_run:
            print(
                json.dumps(
                    {
                        "subcommand": "clone-voice",
                        "backend": "api",
                        "endpoint": endpoint,
                        "output": str(args.output),
                        "ref_audio": str(args.ref_audio),
                        "ref_audio_probe": ref_meta,
                        "warnings": warnings,
                        "multipart_upload_field": "voice_reference_file",
                        "payload": payload_fields,
                    },
                    indent=2,
                )
            )
            return 0

        raw_audio = http_post_voice_clone_multipart(
            endpoint,
            api_key=api_key,
            ref_audio_path=args.ref_audio.resolve(),
            fields=payload_fields,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(raw_audio)
        print(f"[ok] Cloned voice audio ({len(raw_audio)} bytes) -> {args.output}")
        return 0

    # ComfyUI backend (F5-TTS)
    wf_path = WORKFLOWS_DIR / "f5_tts_voice_clone.json"
    workflow = comfy_runner.load_workflow(wf_path)
    output_prefix = args.output.stem

    if args.dry_run:
        patched = patch_f5_workflow(
            workflow,
            ref_audio_ref=args.ref_audio.name,
            ref_text=args.ref_text,
            target_text=text,
            output_prefix=output_prefix,
            speed=args.speed,
            seed=args.seed,
        )
        print(
            json.dumps(
                {
                    "subcommand": "clone-voice",
                    "backend": "comfy",
                    "workflow_file": str(wf_path),
                    "output": str(args.output),
                    "ref_audio": str(args.ref_audio),
                    "ref_audio_probe": ref_meta,
                    "warnings": warnings,
                    "validated_node_types": comfy_runner.validate_workflow_graph(patched),
                    "patched_workflow": patched,
                },
                indent=2,
            )
        )
        return 0

    comfy_url = comfy_runner.resolve_comfy_url(args.comfy_url)
    uploaded_ref = upload_to_comfy(comfy_url, args.ref_audio)
    live_wf = patch_f5_workflow(
        workflow,
        ref_audio_ref=uploaded_ref,
        ref_text=args.ref_text,
        target_text=text,
        output_prefix=output_prefix,
        speed=args.speed,
        seed=args.seed,
    )
    prompt_resp = comfy_runner.http_post_json(
        f"{comfy_url}/prompt",
        {"prompt": live_wf, "client_id": uuid.uuid4().hex},
    )
    prompt_id = str(prompt_resp.get("prompt_id") or "")
    if not prompt_id:
        raise RuntimeError(f"ComfyUI /prompt did not return prompt_id: {prompt_resp}")
    outputs = wait_for_comfy_outputs(comfy_url, prompt_id)
    audio_outs = [o for o in outputs if o["media_key"] == "audio"] or outputs
    chosen = audio_outs[0]
    raw_bytes = comfy_runner.download_view_file(
        comfy_url, chosen["filename"], chosen["subfolder"], chosen["type"]
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temp_download = args.output.with_name(f".tmp_{Path(chosen['filename']).name}")
    temp_download.write_bytes(raw_bytes)
    try:
        transcode_if_needed(temp_download, args.output)
    finally:
        if temp_download.exists() and temp_download != args.output:
            temp_download.unlink()
    print(f"[ok] Cloned voice audio -> {args.output}")
    return 0


def handle_foley(args: argparse.Namespace) -> int:
    """Execute or dry-run the foley subcommand (MMAudio on ComfyUI)."""
    video_meta: dict[str, Any] | None = None
    warnings: list[str] = []
    if args.video.is_file() and shutil.which("ffprobe"):
        video_meta = probe_video(args.video)
    elif not args.dry_run:
        raise FileNotFoundError(f"Input video not found: {args.video}")
    else:
        warnings.append(
            f"Input video '{args.video}' not found on disk during --dry-run; using fallback 8.0s / 24.0 fps."
        )

    duration_sec = float(video_meta["duration_sec"]) if video_meta else 8.0
    fps = float(video_meta["fps"]) if video_meta else 24.0
    if duration_sec <= 0:
        duration_sec = 8.0

    wf_path = WORKFLOWS_DIR / "mmaudio_video_foley.json"
    workflow = comfy_runner.load_workflow(wf_path)
    output_prefix = args.output.stem

    for w in warnings:
        print(f"[warn] {w}", file=sys.stderr)

    if args.dry_run:
        patched = patch_mmaudio_workflow(
            workflow,
            video_ref=args.video.name,
            prompt=args.prompt,
            negative_prompt=args.negative_prompt,
            output_prefix=output_prefix,
            duration_sec=duration_sec,
            fps=fps,
            steps=args.steps,
            cfg=args.cfg,
            seed=args.seed,
        )
        print(
            json.dumps(
                {
                    "subcommand": "foley",
                    "workflow_file": str(wf_path),
                    "video": str(args.video),
                    "video_probe": video_meta,
                    "output": str(args.output),
                    "warnings": warnings,
                    "validated_node_types": comfy_runner.validate_workflow_graph(patched),
                    "patched_workflow": patched,
                },
                indent=2,
            )
        )
        return 0

    comfy_url = comfy_runner.resolve_comfy_url(args.comfy_url)
    uploaded_vid = upload_to_comfy(comfy_url, args.video)
    live_wf = patch_mmaudio_workflow(
        workflow,
        video_ref=uploaded_vid,
        prompt=args.prompt,
        negative_prompt=args.negative_prompt,
        output_prefix=output_prefix,
        duration_sec=duration_sec,
        fps=fps,
        steps=args.steps,
        cfg=args.cfg,
        seed=args.seed,
    )
    prompt_resp = comfy_runner.http_post_json(
        f"{comfy_url}/prompt",
        {"prompt": live_wf, "client_id": uuid.uuid4().hex},
    )
    prompt_id = str(prompt_resp.get("prompt_id") or "")
    if not prompt_id:
        raise RuntimeError(f"ComfyUI /prompt did not return prompt_id: {prompt_resp}")
    outputs = wait_for_comfy_outputs(comfy_url, prompt_id)

    want_video = args.output.suffix.lower() in VIDEO_EXTS
    preferred_keys = ("videos", "gifs") if want_video else ("audio",)
    matching = [o for o in outputs if o["media_key"] in preferred_keys] or outputs
    chosen = matching[0]
    raw_bytes = comfy_runner.download_view_file(
        comfy_url, chosen["filename"], chosen["subfolder"], chosen["type"]
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temp_download = args.output.with_name(f".tmp_{Path(chosen['filename']).name}")
    temp_download.write_bytes(raw_bytes)
    try:
        transcode_if_needed(temp_download, args.output)
    finally:
        if temp_download.exists() and temp_download != args.output:
            temp_download.unlink()
    print(f"[ok] Synced foley output -> {args.output}")
    return 0


def run_ffmpeg_checked(cmd: list[str], label: str) -> None:
    """Run an ffmpeg command and raise a clear error if it fails."""
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg {label} failed:\nCommand: {' '.join(cmd)}\n{res.stderr.strip()}")


def build_stem_metrics(stem_path: Path, out_dir: Path, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """Collect ffprobe + ebur128 metrics for a normalized WAV stem or master mix."""
    audio_info = probe_audio(stem_path)
    loudness = measure_loudness(stem_path)
    rel = stem_path.relative_to(out_dir).as_posix()
    entry: dict[str, Any] = {
        "path": str(stem_path),
        "relative_path": rel,
        "duration_sec": audio_info["duration_sec"],
        "sample_rate": audio_info["sample_rate"],
        "channels": audio_info["channels"],
        "codec": audio_info["codec_name"],
        "integrated_lufs": loudness["integrated_lufs"],
        "lra_lu": loudness["lra_lu"],
        "true_peak_dbtp": loudness["true_peak_dbtp"],
    }
    if extra:
        entry.update(extra)
    return entry


def handle_mix_stems(args: argparse.Namespace) -> int:
    """Execute or dry-run multi-stem normalization, dialogue sidechain ducking, and master mix."""
    stem_inputs: dict[str, Path] = {}
    if args.dialogue is not None:
        stem_inputs["dialogue"] = args.dialogue
    if args.sfx is not None:
        stem_inputs["sfx"] = args.sfx
    if args.music is not None:
        stem_inputs["music"] = args.music

    if not stem_inputs:
        raise ValueError("Provide at least one stem (--dialogue, --sfx, or --music).")

    if not args.dry_run:
        for role, path in stem_inputs.items():
            if not path.is_file():
                raise FileNotFoundError(f"Stem '{role}' file not found: {path}")
        if args.mux_video is not None and not args.mux_video.is_file():
            raise FileNotFoundError(f"Mux video not found: {args.mux_video}")

    out_dir = args.out_dir
    stems_dir = out_dir / "stems"
    master_wav = out_dir / "master_mix.wav"
    manifest_path = out_dir / "stems_manifest.json"
    mux_out = out_dir / "master_with_mix.mp4" if args.mux_video else None

    duck_active = bool(args.duck_music and "dialogue" in stem_inputs and "music" in stem_inputs)

    stem_filters = {
        "dialogue": "highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=7,aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo",
        "sfx": "loudnorm=I=-20:TP=-2.0:LRA=11,aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo",
        "music": "loudnorm=I=-20:TP=-2.0:LRA=11,aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo",
    }
    sidechain_filter = (
        "sidechaincompress=threshold=0.04:ratio=3.0:attack=20:release=350:knee=4:detection=rms"
    )

    if args.dry_run:
        plan = {
            "subcommand": "mix-stems",
            "out_dir": str(out_dir),
            "target_lufs": args.target_lufs,
            "duck_music_requested": bool(args.duck_music),
            "duck_music_active": duck_active,
            "sidechain_filter": sidechain_filter if duck_active else None,
            "inputs": {k: str(v) for k, v in stem_inputs.items()},
            "outputs": {
                "stems": {k: str(stems_dir / f"{k}.wav") for k in stem_inputs},
                "master_mix": str(master_wav),
                "master_with_mix": str(mux_out) if mux_out else None,
                "stems_manifest": str(manifest_path),
            },
            "stem_filters": {k: stem_filters[k] for k in stem_inputs},
        }
        print(json.dumps(plan, indent=2))
        return 0

    ffmpeg_bin = require_binary("ffmpeg")
    stems_dir.mkdir(parents=True, exist_ok=True)

    stem_paths: dict[str, Path] = {}
    stem_metrics: dict[str, dict[str, Any]] = {}

    # 1. Normalize dialogue and sfx first (dialogue needed as sidechain for music)
    for role in ("dialogue", "sfx"):
        if role not in stem_inputs:
            continue
        dest = stems_dir / f"{role}.wav"
        cmd = [
            ffmpeg_bin,
            "-y",
            "-nostdin",
            "-i",
            str(stem_inputs[role]),
            "-af",
            stem_filters[role],
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s24le",
            str(dest),
        ]
        run_ffmpeg_checked(cmd, f"normalize {role}")
        stem_paths[role] = dest
        stem_metrics[role] = build_stem_metrics(dest, out_dir, {"source": str(stem_inputs[role])})

    # 2. Normalize music (with optional dialogue-driven sidechain ducking)
    if "music" in stem_inputs:
        music_dest = stems_dir / "music.wav"
        if duck_active:
            music_probe = probe_audio(stem_inputs["music"])
            music_dur = max(0.1, float(music_probe["duration_sec"]))
            filter_complex = (
                f"[0:a]{stem_filters['music']}[mus_norm];"
                f"[1:a]aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo,"
                f"apad=whole_dur={music_dur:.3f},asetpts=PTS-STARTPTS[dlg_sc];"
                f"[mus_norm][dlg_sc]{sidechain_filter}[mus_out]"
            )
            cmd = [
                ffmpeg_bin,
                "-y",
                "-nostdin",
                "-i",
                str(stem_inputs["music"]),
                "-i",
                str(stem_paths["dialogue"]),
                "-filter_complex",
                filter_complex,
                "-map",
                "[mus_out]",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-c:a",
                "pcm_s24le",
                str(music_dest),
            ]
            run_ffmpeg_checked(cmd, "normalize+duck music")
        else:
            cmd = [
                ffmpeg_bin,
                "-y",
                "-nostdin",
                "-i",
                str(stem_inputs["music"]),
                "-af",
                stem_filters["music"],
                "-ar",
                "48000",
                "-ac",
                "2",
                "-c:a",
                "pcm_s24le",
                str(music_dest),
            ]
            run_ffmpeg_checked(cmd, "normalize music")

        stem_paths["music"] = music_dest
        stem_metrics["music"] = build_stem_metrics(
            music_dest,
            out_dir,
            {"source": str(stem_inputs["music"]), "sidechain_ducked": duck_active},
        )

    # 3. Mix normalized stems into master_mix.wav at target LUFS
    ordered_roles = [r for r in ("dialogue", "sfx", "music") if r in stem_paths]
    mix_cmd = [ffmpeg_bin, "-y", "-nostdin"]
    for role in ordered_roles:
        mix_cmd.extend(["-i", str(stem_paths[role])])

    if len(ordered_roles) == 1:
        filter_expr = f"[0:a]loudnorm=I={args.target_lufs:.2f}:TP=-1.5:LRA=11[master]"
    else:
        in_labels = "".join(f"[{idx}:a]" for idx in range(len(ordered_roles)))
        filter_expr = (
            f"{in_labels}amix=inputs={len(ordered_roles)}:duration=longest:"
            f"dropout_transition=2:normalize=0,"
            f"loudnorm=I={args.target_lufs:.2f}:TP=-1.5:LRA=11[master]"
        )

    mix_cmd.extend(
        [
            "-filter_complex",
            filter_expr,
            "-map",
            "[master]",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s24le",
            str(master_wav),
        ]
    )
    run_ffmpeg_checked(mix_cmd, "master mix")
    master_metrics = build_stem_metrics(master_wav, out_dir, {"target_lufs": args.target_lufs})

    # 4. Optional video mux
    mux_info: dict[str, Any] | None = None
    if mux_out is not None and args.mux_video is not None:
        mux_cmd = [
            ffmpeg_bin,
            "-y",
            "-nostdin",
            "-i",
            str(args.mux_video),
            "-i",
            str(master_wav),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "256k",
            "-shortest",
            str(mux_out),
        ]
        run_ffmpeg_checked(mux_cmd, "mux video")
        vid_meta = probe_video(mux_out)
        mux_info = {
            "path": str(mux_out),
            "relative_path": mux_out.relative_to(out_dir).as_posix(),
            "source_video": str(args.mux_video),
            "duration_sec": vid_meta["duration_sec"],
            "fps": vid_meta["fps"],
            "width": vid_meta["width"],
            "height": vid_meta["height"],
        }

    # 5. Write NLE-ready stems_manifest.json
    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "format": "48kHz_stereo_pcm_s24le",
        "target_lufs": args.target_lufs,
        "duck_music": duck_active,
        "stems": stem_metrics,
        "master_mix": master_metrics,
        "master_with_mix": mux_info,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(
        f"[ok] Mixed {len(ordered_roles)} stem(s) -> {master_wav} "
        f"(I={master_metrics['integrated_lufs']} LUFS, peak={master_metrics['true_peak_dbtp']} dBTP)"
    )
    print(f"[ok] Wrote NLE stem manifest -> {manifest_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Open Audio & Sound Design Studio CLI: voice cloning, video-to-foley, and multi-stem mixing."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # clone-voice
    p_clone = subparsers.add_parser(
        "clone-voice",
        help="Zero-shot voice cloning via ComfyUI F5-TTS or OpenAI-compatible /v1/audio/speech.",
    )
    p_clone.add_argument("--ref-audio", type=Path, required=True, help="Reference voice WAV/MP3 (ideal 10-30s dry speech)")
    p_clone.add_argument("--ref-text", default="", help="Exact transcript of --ref-audio")
    p_clone.add_argument("--text", default="", help="Target spoken line to synthesize")
    p_clone.add_argument("--text-file", type=Path, default=None, help="UTF-8 file containing target spoken text")
    p_clone.add_argument("--output", "-o", type=Path, required=True, help="Output audio path (e.g. out.wav)")
    p_clone.add_argument(
        "--backend",
        choices=["comfy", "api"],
        default="comfy",
        help="Execution backend: local ComfyUI F5-TTS (comfy) or /v1/audio/speech (api). Default: comfy",
    )
    p_clone.add_argument("--speed", type=float, default=1.0, help="Speech speed multiplier (default: 1.0)")
    p_clone.add_argument("--seed", type=int, default=42, help="Random seed (default: 42)")
    p_clone.add_argument("--comfy-url", default=None, help="Override COMFYUI_URL")
    p_clone.add_argument("--api-base-url", default=None, help="Override TTS_API_BASE_URL for --backend api")
    p_clone.add_argument("--model", default=None, help="Override TTS_MODEL for --backend api")
    p_clone.add_argument("--dry-run", action="store_true", help="Print validated workflow/payload without network calls")

    # foley
    p_foley = subparsers.add_parser(
        "foley",
        help="Generate video-synchronized foley SFX via ComfyUI MMAudio.",
    )
    p_foley.add_argument("--video", type=Path, required=True, help="Input video clip (.mp4)")
    p_foley.add_argument("--prompt", required=True, help="Foley sound description (physical surface + action + ambience)")
    p_foley.add_argument(
        "--negative-prompt",
        default="music, speech, singing, muffled, distorted, static noise",
        help="Negative foley prompt",
    )
    p_foley.add_argument("--output", "-o", type=Path, required=True, help="Output path (foley.wav or foley.mp4)")
    p_foley.add_argument("--steps", type=int, default=25, help="MMAudio sampling steps (default: 25)")
    p_foley.add_argument("--cfg", type=float, default=4.5, help="Classifier-free guidance scale (default: 4.5)")
    p_foley.add_argument("--seed", type=int, default=42, help="Random seed (default: 42)")
    p_foley.add_argument("--comfy-url", default=None, help="Override COMFYUI_URL")
    p_foley.add_argument("--dry-run", action="store_true", help="Print validated workflow and plan without network calls")

    # mix-stems
    p_mix = subparsers.add_parser(
        "mix-stems",
        help="Normalize separated stems, sidechain-duck music under dialogue, and export master_mix.wav + manifest.",
    )
    p_mix.add_argument("--dialogue", type=Path, default=None, help="Dialogue WAV/audio stem")
    p_mix.add_argument("--sfx", type=Path, default=None, help="SFX/foley WAV/audio stem")
    p_mix.add_argument("--music", type=Path, default=None, help="Music underscore WAV/audio stem")
    p_mix.add_argument("--out-dir", type=Path, required=True, help="Output directory for stems, master_mix.wav, and manifest")
    p_mix.add_argument("--target-lufs", type=float, default=-14.0, help="Target integrated loudness in LUFS (default: -14.0)")
    p_mix.add_argument(
        "--duck-music",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Sidechain-duck music by -6 to -10 dB when dialogue speaks (default: true)",
    )
    p_mix.add_argument("--mux-video", type=Path, default=None, help="Optional video MP4 to mux with master_mix.wav")
    p_mix.add_argument("--dry-run", action="store_true", help="Print mixing plan without running ffmpeg")

    return parser


def main(argv: list[str] | None = None) -> int:
    comfy_runner.load_dotenv(Path.cwd())
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "clone-voice":
            return handle_clone_voice(args)
        if args.command == "foley":
            return handle_foley(args)
        if args.command == "mix-stems":
            return handle_mix_stems(args)
        parser.print_help()
        return 2
    except Exception as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
