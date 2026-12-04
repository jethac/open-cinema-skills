#!/usr/bin/env python3
"""Automated post-render shot QC: ffprobe metadata, black/freeze/silence detection, and 3-frame strips."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


def find_font_file() -> str:
    candidates = [
        "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/System/Library/Fonts/Menlo.ttc",
    ]
    for c in candidates:
        if Path(c).exists():
            # Escape Windows drive colon for ffmpeg drawtext filter
            return c.replace(":", "\\:")
    return ""


def esc_text(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\u2019")
        .replace(",", "\\,")
    )


def parse_fps(rate_str: str | None) -> float | None:
    if not rate_str or rate_str in ("0/0", "N/A"):
        return None
    if "/" in rate_str:
        num_s, den_s = rate_str.split("/", 1)
        try:
            num = float(num_s)
            den = float(den_s)
            return round(num / den, 3) if den != 0 else None
        except ValueError:
            return None
    try:
        return round(float(rate_str), 3)
    except ValueError:
        return None


def probe_clip(clip_path: Path) -> dict:
    """Probe duration, resolution, fps, and audio stream presence via ffprobe."""
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration:stream=codec_type,width,height,r_frame_rate,avg_frame_rate",
        "-of", "json",
        str(clip_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {clip_path}: {proc.stderr.strip()}")

    info = json.loads(proc.stdout or "{}")
    fmt = info.get("format", {})
    streams = info.get("streams", [])

    duration: float | None = None
    if fmt.get("duration") is not None:
        try:
            duration = round(float(fmt["duration"]), 3)
        except ValueError:
            duration = None

    width: int | None = None
    height: int | None = None
    fps: float | None = None
    has_audio = False

    for st in streams:
        ctype = st.get("codec_type")
        if ctype == "video" and width is None:
            width = st.get("width")
            height = st.get("height")
            fps = parse_fps(st.get("avg_frame_rate")) or parse_fps(st.get("r_frame_rate"))
        elif ctype == "audio":
            has_audio = True

    return {
        "duration_sec": duration,
        "width": width,
        "height": height,
        "fps": fps,
        "has_audio": has_audio,
    }


_BLACK_RE = re.compile(r"black_start:([\d.]+)\s+black_end:([\d.]+)\s+black_duration:([\d.]+)")
_FREEZE_START_RE = re.compile(r"lavfi\.freezedetect\.freeze_start:\s*([\d.]+)")
_FREEZE_DUR_RE = re.compile(r"lavfi\.freezedetect\.freeze_duration:\s*([\d.]+)")
_FREEZE_END_RE = re.compile(r"lavfi\.freezedetect\.freeze_end:\s*([\d.]+)")
_SILENCE_START_RE = re.compile(r"silence_start:\s*([\d.]+)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*([\d.]+)\s*\|\s*silence_duration:\s*([\d.]+)")


def detect_anomalies(clip_path: Path, has_audio: bool, clip_duration: float | None) -> dict:
    """Run ffmpeg blackdetect, freezedetect, and silencedetect in a single pass."""
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-nostats",
        "-i", str(clip_path),
        "-vf", "blackdetect=d=0.5,freezedetect=n=0.003:d=2.0",
    ]
    if has_audio:
        cmd.extend(["-af", "silencedetect=n=-45dB:d=2.5"])
    else:
        cmd.append("-an")
    cmd.extend(["-f", "null", "-"])

    proc = subprocess.run(cmd, capture_output=True, text=True)
    stderr = proc.stderr or ""

    black_events: list[dict] = []
    for m in _BLACK_RE.finditer(stderr):
        black_events.append({
            "start": round(float(m.group(1)), 3),
            "end": round(float(m.group(2)), 3),
            "duration": round(float(m.group(3)), 3),
        })

    freeze_events: list[dict] = []
    pending_freeze_start: float | None = None
    pending_freeze_dur: float | None = None
    for line in stderr.splitlines():
        ms = _FREEZE_START_RE.search(line)
        if ms:
            pending_freeze_start = round(float(ms.group(1)), 3)
            continue
        md = _FREEZE_DUR_RE.search(line)
        if md:
            pending_freeze_dur = round(float(md.group(1)), 3)
            continue
        me = _FREEZE_END_RE.search(line)
        if me:
            end_t = round(float(me.group(1)), 3)
            start_t = pending_freeze_start if pending_freeze_start is not None else max(0.0, round(end_t - (pending_freeze_dur or 0.0), 3))
            dur_t = pending_freeze_dur if pending_freeze_dur is not None else round(max(0.0, end_t - start_t), 3)
            freeze_events.append({"start": start_t, "end": end_t, "duration": dur_t})
            pending_freeze_start = None
            pending_freeze_dur = None

    # Handle freeze that extends to EOF without a freeze_end line
    if pending_freeze_start is not None:
        end_t = clip_duration if clip_duration is not None else pending_freeze_start
        dur_t = pending_freeze_dur if pending_freeze_dur is not None else round(max(0.0, end_t - pending_freeze_start), 3)
        if dur_t >= 2.0:
            freeze_events.append({"start": pending_freeze_start, "end": round(end_t, 3), "duration": dur_t})

    silence_events: list[dict] = []
    pending_silence_start: float | None = None
    for line in stderr.splitlines():
        ms = _SILENCE_START_RE.search(line)
        if ms:
            pending_silence_start = round(float(ms.group(1)), 3)
            continue
        me = _SILENCE_END_RE.search(line)
        if me:
            end_t = round(float(me.group(1)), 3)
            dur_t = round(float(me.group(2)), 3)
            start_t = pending_silence_start if pending_silence_start is not None else max(0.0, round(end_t - dur_t, 3))
            silence_events.append({"start": start_t, "end": end_t, "duration": dur_t})
            pending_silence_start = None

    if pending_silence_start is not None and clip_duration is not None:
        dur_t = round(max(0.0, clip_duration - pending_silence_start), 3)
        if dur_t >= 2.5:
            silence_events.append({"start": pending_silence_start, "end": round(clip_duration, 3), "duration": dur_t})

    return {
        "black_events": black_events,
        "freeze_events": freeze_events,
        "silence_events": silence_events,
    }


def extract_strip(
    clip_path: Path,
    shot: dict,
    actual_dur: float,
    status: str,
    out_jpg: Path,
    font_arg: str,
) -> None:
    """Extract a 3-frame labeled strip (10%, 50%, 90% of duration) into out_jpg."""
    tmp_dir = out_jpg.parent / f"_strip_{shot['id']}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    fspec = f":fontfile='{font_arg}'" if font_arg else ""

    tile_w, tile_h = 426, 240
    pcts = [0.10, 0.50, 0.90]
    frame_paths: list[Path] = []

    try:
        for idx, pct in enumerate(pcts):
            ts = max(0.05, min(max(0.05, actual_dur - 0.05), actual_dur * pct))
            fpath = tmp_dir / f"f{idx}.png"
            tag = esc_text(f"{shot['id']} | {int(pct * 100)}% ({ts:.1f}s) | {status}")
            vf = (
                f"scale={tile_w}:{tile_h}:force_original_aspect_ratio=decrease,"
                f"pad={tile_w}:{tile_h}:(ow-iw)/2:(oh-ih)/2:color=0x111518,"
                f"drawbox=x=0:y={tile_h - 26}:w={tile_w}:h=26:color=black@0.72:t=fill,"
                f"drawtext=text='{tag}'{fspec}:expansion=none:fontcolor=white:fontsize=13:x=8:y={tile_h - 20}"
            )
            cmd = [
                "ffmpeg", "-y",
                "-ss", f"{ts:.3f}",
                "-i", str(clip_path),
                "-frames:v", "1",
                "-update", "1",
                "-vf", vf,
                str(fpath),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0:
                raise RuntimeError(f"strip frame failed for {shot['id']} at {ts:.2f}s:\n{proc.stderr[-800:]}")
            frame_paths.append(fpath)

        cmd_tile = [
            "ffmpeg", "-y",
            "-i", str(frame_paths[0]),
            "-i", str(frame_paths[1]),
            "-i", str(frame_paths[2]),
            "-filter_complex", "hstack=inputs=3",
            "-frames:v", "1",
            "-q:v", "3",
            str(out_jpg),
        ]
        proc = subprocess.run(cmd_tile, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"strip hstack failed for {shot['id']}:\n{proc.stderr[-800:]}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def evaluate_shot(shot: dict, clips_dir: Path, out_dir: Path, strips: bool, font_arg: str) -> dict:
    sid = shot["id"]
    target_dur = float(shot.get("duration_sec", 0))
    clip_path = clips_dir / f"{sid}.mp4"

    result: dict = {
        "id": sid,
        "act": shot.get("act"),
        "category": shot.get("category"),
        "title": shot.get("title", ""),
        "clip_path": str(clip_path),
        "exists": clip_path.exists(),
        "target_duration_sec": target_dur,
        "actual_duration_sec": None,
        "duration_drift_sec": None,
        "resolution": None,
        "fps": None,
        "has_audio": False,
        "black_events": [],
        "freeze_events": [],
        "silence_events": [],
        "issues": [],
        "status": "PASS",
        "strip_path": None,
    }

    if not clip_path.exists():
        result["status"] = "FAIL"
        result["issues"].append("missing clip file")
        return result

    probe = probe_clip(clip_path)
    actual_dur = probe["duration_sec"]
    result["actual_duration_sec"] = actual_dur
    result["resolution"] = f"{probe['width']}x{probe['height']}" if probe["width"] and probe["height"] else None
    result["fps"] = probe["fps"]
    result["has_audio"] = probe["has_audio"]

    issues: list[str] = []
    status = "PASS"

    def escalate(new_level: str) -> None:
        nonlocal status
        order = {"PASS": 0, "WARN": 1, "FAIL": 2}
        if order[new_level] > order[status]:
            status = new_level

    if actual_dur is None or actual_dur <= 0:
        escalate("FAIL")
        issues.append("unreadable or zero duration")
    elif target_dur > 0:
        drift = round(actual_dur - target_dur, 3)
        result["duration_drift_sec"] = drift
        if actual_dur < target_dur * 0.5:
            escalate("FAIL")
            issues.append(f"duration <50% target ({actual_dur:.2f}s vs {target_dur:.2f}s)")
        elif abs(drift) > 1.2:
            escalate("WARN")
            issues.append(f"duration drift {drift:+.2f}s (>{1.2}s)")

    if not probe["has_audio"]:
        escalate("WARN")
        issues.append("no audio stream")

    anomalies = detect_anomalies(clip_path, probe["has_audio"], actual_dur)
    result["black_events"] = anomalies["black_events"]
    result["freeze_events"] = anomalies["freeze_events"]
    result["silence_events"] = anomalies["silence_events"]

    if anomalies["black_events"]:
        total_black = sum(e["duration"] for e in anomalies["black_events"])
        if actual_dur and total_black >= actual_dur * 0.5:
            escalate("FAIL")
        else:
            escalate("WARN")
        issues.append(f"blackdetect ({len(anomalies['black_events'])}x, {total_black:.1f}s)")

    if anomalies["freeze_events"]:
        total_freeze = sum(e["duration"] for e in anomalies["freeze_events"])
        if actual_dur and total_freeze >= actual_dur * 0.5:
            escalate("FAIL")
        else:
            escalate("WARN")
        issues.append(f"freezedetect ({len(anomalies['freeze_events'])}x, {total_freeze:.1f}s)")

    if anomalies["silence_events"]:
        total_silence = sum(e["duration"] for e in anomalies["silence_events"])
        escalate("WARN")
        issues.append(f"silencedetect ({len(anomalies['silence_events'])}x, {total_silence:.1f}s)")

    result["status"] = status
    result["issues"] = issues

    if strips and actual_dur and actual_dur > 0:
        strip_path = out_dir / f"{sid}_strip.jpg"
        extract_strip(clip_path, shot, actual_dur, status, strip_path, font_arg)
        result["strip_path"] = str(strip_path)

    return result


def print_table(results: list[dict]) -> None:
    header = f"{'SHOT':<6} {'CAT':<10} {'STATUS':<6} {'TARGET':>7} {'ACTUAL':>7} {'DRIFT':>7} {'RES':<11} {'FPS':>6} {'AUD':<3}  ISSUES"
    print(header)
    print("-" * len(header))
    for r in results:
        tgt = f"{r['target_duration_sec']:.1f}s"
        act = f"{r['actual_duration_sec']:.2f}s" if r["actual_duration_sec"] is not None else "-"
        dft = f"{r['duration_drift_sec']:+.2f}s" if r["duration_drift_sec"] is not None else "-"
        res = r["resolution"] or "-"
        fps = f"{r['fps']:.1f}" if r["fps"] is not None else "-"
        aud = "yes" if r["has_audio"] else "no"
        iss = "; ".join(r["issues"]) if r["issues"] else "ok"
        print(f"{r['id']:<6} {str(r['category'] or ''):<10} {r['status']:<6} {tgt:>7} {act:>7} {dft:>7} {res:<11} {fps:>6} {aud:<3}  {iss}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Automated post-render QC: ffprobe checks, black/freeze/silence detection, and 3-frame strips."
    )
    parser.add_argument("manifest", type=Path, help="Path to manifest.json")
    parser.add_argument("--clips-dir", type=Path, default=None, help="Directory holding <shot_id>.mp4 clips")
    parser.add_argument("--out-dir", type=Path, default=None, help="Directory for qc_report.json and *_strip.jpg")
    parser.add_argument(
        "--strips",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Generate 3-frame (10%%/50%%/90%%) QC strips per clip (default: enabled)",
    )
    args = parser.parse_args()

    manifest_path = args.manifest.resolve()
    manifest_dir = manifest_path.parent
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    shots = data.get("shots", [])

    clips_dir = (args.clips_dir or (manifest_dir / "renders" / "clips")).resolve()
    out_dir = (args.out_dir or (manifest_dir / "renders" / "qc")).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    font_arg = find_font_file()

    results: list[dict] = []
    skipped_title_cards = 0

    for shot in shots:
        if shot.get("category") == "title_card":
            skipped_title_cards += 1
            continue
        results.append(evaluate_shot(shot, clips_dir, out_dir, args.strips, font_arg))

    counts = {
        "pass": sum(1 for r in results if r["status"] == "PASS"),
        "warn": sum(1 for r in results if r["status"] == "WARN"),
        "fail": sum(1 for r in results if r["status"] == "FAIL"),
        "total_checked": len(results),
        "skipped_title_cards": skipped_title_cards,
    }

    flagged = [r["id"] for r in results if r["status"] in ("FAIL", "WARN")]
    reroll_cmd = (
        f"python scripts/render_pipeline.py {manifest_path} --shots {','.join(flagged)} --force"
        if flagged
        else None
    )

    report = {
        "manifest": str(manifest_path),
        "clips_dir": str(clips_dir),
        "out_dir": str(out_dir),
        "summary": counts,
        "reroll_command": reroll_cmd,
        "shots": results,
    }
    report_path = out_dir / "qc_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print_table(results)
    print()
    print(
        f"Summary: {counts['pass']} PASS, {counts['warn']} WARN, {counts['fail']} FAIL "
        f"(checked {counts['total_checked']}, skipped {skipped_title_cards} title_card)"
    )
    print(f"Report:  {report_path}")
    if reroll_cmd:
        print(f"Re-roll: {reroll_cmd}")
    else:
        print("Re-roll: none needed (all checked shots passed)")

    return 1 if counts["fail"] > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
