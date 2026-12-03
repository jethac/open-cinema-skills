#!/usr/bin/env python3
"""Assemble rendered clips, programmatic title cards, and optional simulated-gameplay HUDs into a master MP4."""

from __future__ import annotations

import argparse
import json
import math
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
        .replace("%", "\\%")
        .replace(",", "\\,")
    )


def run_ffmpeg(cmd: list[str], label: str) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed during {label}:\n{proc.stderr[-1500:]}")


def render_title_card(
    shot: dict,
    out_path: Path,
    width: int,
    height: int,
    fps: int,
    font_arg: str,
) -> None:
    dur = int(shot["duration_sec"])
    tc = shot.get("title_card") or {}
    bg = tc.get("bg_color", "0x0B1012")
    headline = esc_text(tc.get("headline", shot.get("title", "")))
    subtitle = esc_text(tc.get("subtitle", ""))
    kicker = esc_text(tc.get("kicker", ""))

    fspec = f":fontfile='{font_arg}'" if font_arg else ""
    filters = [f"format=yuv420p"]
    if kicker:
        filters.append(
            f"drawtext=text='{kicker}'{fspec}:fontcolor=0x9CB3A6:fontsize={max(16, height // 38)}"
            f":x=(w-text_w)/2:y=(h/2)-{height // 8}"
        )
    filters.append(
        f"drawtext=text='{headline}'{fspec}:fontcolor=0xF3EFE4:fontsize={max(36, height // 11)}"
        f":x=(w-text_w)/2:y=(h-text_h)/2-{height // 28}"
    )
    if subtitle:
        filters.append(
            f"drawtext=text='{subtitle}'{fspec}:fontcolor=0xD8A866:fontsize={max(18, height // 30)}"
            f":x=(w-text_w)/2:y=(h/2)+{height // 13}"
        )
    fade_out_start = max(0.0, dur - 0.6)
    filters.append(f"fade=t=in:st=0:d=0.45,fade=t=out:st={fade_out_start:.2f}:d=0.55")

    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", f"color=c={bg}:s={width}x{height}:r={fps}:d={dur}",
        "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={dur}",
        "-vf", ",".join(filters),
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-shortest", str(out_path),
    ]
    run_ffmpeg(cmd, f"title_card {shot['id']}")


def normalize_clip(
    src_mp4: Path,
    shot: dict,
    defaults: dict,
    out_path: Path,
    width: int,
    height: int,
    fps: int,
    font_arg: str,
    no_hud: bool,
) -> None:
    dur = int(shot["duration_sec"])
    fspec = f":fontfile='{font_arg}'" if font_arg else ""

    vf = [
        f"scale={width}:{height}:force_original_aspect_ratio=increase",
        f"crop={width}:{height}",
        f"fps={fps}",
        "setsar=1",
    ]

    hud = shot.get("hud")
    hud_enabled = bool(defaults.get("gameplay_hud_enabled", True)) and not no_hud
    if shot.get("category") == "gameplay" and hud and hud_enabled:
        pad = max(16, width // 64)
        box_w = min(430, int(width * 0.34))
        box_h = 84
        rx = width - box_w - pad
        ry = pad

        # Top-right PNW telemetry pill (clock, location, dual ledger)
        vf.append(f"drawbox=x={rx}:y={ry}:w={box_w}:h={box_h}:color=0x0C1315@0.76:t=fill")
        vf.append(f"drawbox=x={rx}:y={ry}:w={box_w}:h=2:color=0xC99A5B@0.9:t=fill")
        if hud.get("day_time"):
            vf.append(
                f"drawtext=text='{esc_text(hud['day_time'])}'{fspec}:fontcolor=0xF0EAD6:fontsize=15"
                f":x={rx + 12}:y={ry + 11}"
            )
        if hud.get("location"):
            vf.append(
                f"drawtext=text='{esc_text(hud['location'])}'{fspec}:fontcolor=0x9CB8AA:fontsize=13"
                f":x={rx + 12}:y={ry + 33}"
            )
        ledger = f"CLEAN {hud.get('clean_cash', '$0')}   |   OFF-BOOK {hud.get('offbook_cash', '$0')}"
        vf.append(
            f"drawtext=text='{esc_text(ledger)}'{fspec}:fontcolor=0xE2B86B:fontsize=14"
            f":x={rx + 12}:y={ry + 55}"
        )

        # Bottom-left status + objective strip
        bl_w = min(560, int(width * 0.46))
        bl_h = 56
        by = height - bl_h - pad
        vf.append(f"drawbox=x={pad}:y={by}:w={bl_w}:h={bl_h}:color=0x0C1315@0.74:t=fill")
        vf.append(f"drawbox=x={pad}:y={by}:w=3:h={bl_h}:color=0x6FA387@0.95:t=fill")
        if hud.get("status"):
            vf.append(
                f"drawtext=text='{esc_text(hud['status'])}'{fspec}:fontcolor=0xE8F1EC:fontsize=14"
                f":x={pad + 14}:y={by + 10}"
            )
        if hud.get("objective"):
            vf.append(
                f"drawtext=text='{esc_text(hud['objective'])}'{fspec}:fontcolor=0xB7C7BE:fontsize=13"
                f":x={pad + 14}:y={by + 31}"
            )

        if defaults.get("simulated_gameplay_badge", True):
            vf.append(f"drawbox=x={pad}:y={pad}:w=210:h=26:color=0x0C1315@0.62:t=fill")
            vf.append(
                f"drawtext=text='SIMULATED GAMEPLAY'{fspec}:fontcolor=0xD8E2DC@0.85:fontsize=12"
                f":x={pad + 12}:y={pad + 7}"
            )

    vf.append("format=yuv420p")

    # Probe whether source has an audio stream
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(src_mp4)],
        capture_output=True, text=True,
    )
    has_audio = bool(probe.stdout.strip())

    fade_out_audio = max(0.0, dur - 0.15)
    if has_audio:
        cmd = [
            "ffmpeg", "-y", "-i", str(src_mp4),
            "-t", str(dur),
            "-vf", ",".join(vf),
            "-af", f"aresample=48000,aformat=channel_layouts=stereo,afade=t=in:st=0:d=0.1,afade=t=out:st={fade_out_audio:.2f}:d=0.15",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            str(out_path),
        ]
    else:
        cmd = [
            "ffmpeg", "-y", "-i", str(src_mp4),
            "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={dur}",
            "-t", str(dur),
            "-vf", ",".join(vf),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-shortest", str(out_path),
        ]
    run_ffmpeg(cmd, f"normalize {shot['id']}")


def build_contact_sheet(
    shot_items: list[tuple[dict, Path]],
    out_jpg: Path,
    font_arg: str,
) -> None:
    thumbs_dir = out_jpg.parent / "_thumbs"
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    fspec = f":fontfile='{font_arg}'" if font_arg else ""
    thumb_paths: list[Path] = []

    for idx, (shot, clip_path) in enumerate(shot_items):
        mid = max(0.2, shot["duration_sec"] * 0.5)
        label = esc_text(f"{shot['id']} | A{shot.get('act', 0)} | {shot['category'].upper()} | {shot['duration_sec']}s")
        tpath = thumbs_dir / f"{idx:03d}_{shot['id']}.png"
        vf = (
            f"scale=384:216,drawbox=x=0:y=188:w=384:h=28:color=black@0.75:t=fill,"
            f"drawtext=text='{label}'{fspec}:fontcolor=white:fontsize=14:x=8:y=195"
        )
        run_ffmpeg(
            ["ffmpeg", "-y", "-ss", f"{mid:.2f}", "-i", str(clip_path), "-vframes", "1", "-vf", vf, str(tpath)],
            f"thumb {shot['id']}",
        )
        thumb_paths.append(tpath)

    cols = min(5, max(1, len(thumb_paths)))
    rows = math.ceil(len(thumb_paths) / cols)
    list_file = thumbs_dir / "thumbs.txt"
    list_file.write_text("\n".join(f"file '{p.as_posix()}'" for p in thumb_paths), encoding="utf-8")
    run_ffmpeg(
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-vf", f"tile={cols}x{rows}:padding=4:margin=4:color=0x111518",
            "-frames:v", "1", "-q:v", "3", str(out_jpg),
        ],
        "contact_sheet",
    )
    shutil.rmtree(thumbs_dir, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Assemble trailer master MP4 from manifest + rendered clips.")
    parser.add_argument("manifest", type=Path, help="Path to manifest.json")
    parser.add_argument("--output", type=Path, default=None, help="Final output MP4 path")
    parser.add_argument("--clips-dir", type=Path, default=None, help="Directory holding <shot_id>.mp4 clips")
    parser.add_argument("--no-hud", action="store_true", help="Disable simulated-gameplay HUD overlays")
    parser.add_argument("--contact-sheet", action="store_true", help="Generate contact-sheet.jpg for visual QC")
    args = parser.parse_args()

    manifest_path = args.manifest.resolve()
    manifest_dir = manifest_path.parent
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    defaults = data.get("defaults", {})
    shots = data.get("shots", [])

    size_str = defaults.get("output_size", "1280x720")
    width, height = [int(x) for x in size_str.lower().split("x")]
    fps = int(defaults.get("fps", 24))
    clips_dir = (args.clips_dir or (manifest_dir / "renders" / "clips")).resolve()
    staged_dir = manifest_dir / "renders" / "staged"
    staged_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = (args.output or (manifest_dir / "renders" / "trailer-master.mp4")).resolve()
    font_arg = find_font_file()

    staged_items: list[tuple[dict, Path]] = []
    missing: list[str] = []

    for shot in shots:
        sid = shot["id"]
        staged_path = staged_dir / f"{sid}.mp4"
        if shot.get("category") == "title_card":
            render_title_card(shot, staged_path, width, height, fps, font_arg)
            staged_items.append((shot, staged_path))
        else:
            src = clips_dir / f"{sid}.mp4"
            if not src.exists():
                missing.append(f"{sid} ({src})")
                continue
            normalize_clip(src, shot, defaults, staged_path, width, height, fps, font_arg, args.no_hud)
            staged_items.append((shot, staged_path))

    if missing:
        print("Missing rendered clips — run render_pipeline.py first:", file=sys.stderr)
        for m in missing:
            print(f"  MISSING: {m}", file=sys.stderr)
        return 1

    concat_list = staged_dir / "concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.as_posix()}'" for _, p in staged_items),
        encoding="utf-8",
    )

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", str(out_mp4),
        ],
        "master concat",
    )
    print(f"Assembled master MP4: {out_mp4}")

    if args.contact_sheet:
        sheet_path = out_mp4.with_name(f"{out_mp4.stem}-contact-sheet.jpg")
        build_contact_sheet(staged_items, sheet_path, font_arg)
        print(f"Generated contact sheet: {sheet_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
