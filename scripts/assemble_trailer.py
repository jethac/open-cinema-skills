#!/usr/bin/env python3
"""Assemble rendered clips, programmatic title cards, and optional simulated-gameplay HUDs into a master MP4."""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent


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


def escape_filter_path(path: Path) -> str:
    """Escape a filesystem path (including Windows drive colons) for ffmpeg filter options."""
    return path.resolve().as_posix().replace(":", "\\:").replace("'", "\\'")


def run_ffmpeg(cmd: list[str], label: str) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed during {label}:\n{proc.stderr[-1500:]}")


def resolve_target_dimensions(
    defaults: dict,
    upscale: str,
    vertical: bool,
) -> tuple[int, int]:
    if vertical:
        if upscale == "4k":
            return 2160, 3840
        return 1080, 1920

    if upscale == "1080p":
        return 1920, 1080
    if upscale == "4k":
        return 3840, 2160

    size_str = defaults.get("output_size", "1280x720")
    width, height = [int(x) for x in size_str.lower().split("x")]
    return width, height


def _fit_wrapped_block(
    text: str,
    max_width_px: int,
    base_fontsize: int,
    min_fontsize: int,
    wrap_chars: int,
) -> tuple[list[str], int]:
    lines = textwrap.wrap(text, width=wrap_chars, break_long_words=False, break_on_hyphens=False) or [text]
    longest = max(len(line) for line in lines)
    # Approximate monospace/sans glyph advance (~0.62 * fontsize) so text never clips horizontally
    fit_size = int(max_width_px / max(1, longest * 0.62))
    fontsize = max(min_fontsize, min(base_fontsize, fit_size))
    return lines, fontsize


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
    raw_headline = str(tc.get("headline", shot.get("title", "")))
    raw_subtitle = str(tc.get("subtitle", ""))
    raw_kicker = str(tc.get("kicker", ""))

    is_vertical = height > width
    fspec = f":fontfile='{font_arg}'" if font_arg else ""
    filters = ["format=yuv420p"]

    if is_vertical:
        safe_w = int(width * 0.84)
        kicker_lines, kicker_fs = (
            _fit_wrapped_block(raw_kicker, safe_w, max(18, width // 42), 14, 28)
            if raw_kicker
            else ([], 0)
        )
        head_lines, head_fs = _fit_wrapped_block(raw_headline, safe_w, max(38, width // 14), 26, 16)
        sub_lines, sub_fs = (
            _fit_wrapped_block(raw_subtitle, safe_w, max(18, width // 36), 14, 30)
            if raw_subtitle
            else ([], 0)
        )

        head_lh = int(head_fs * 1.25)
        kicker_lh = int(kicker_fs * 1.35)
        sub_lh = int(sub_fs * 1.35)
        head_block_h = len(head_lines) * head_lh
        head_top = (height - head_block_h) // 2

        if kicker_lines:
            k_start = head_top - len(kicker_lines) * kicker_lh - int(height * 0.025)
            for idx, line in enumerate(kicker_lines):
                filters.append(
                    f"drawtext=text='{esc_text(line)}'{fspec}:fontcolor=0x9CB3A6:fontsize={kicker_fs}"
                    f":x=(w-text_w)/2:y={k_start + idx * kicker_lh}"
                )
        for idx, line in enumerate(head_lines):
            filters.append(
                f"drawtext=text='{esc_text(line)}'{fspec}:fontcolor=0xF3EFE4:fontsize={head_fs}"
                f":x=(w-text_w)/2:y={head_top + idx * head_lh}"
            )
        if sub_lines:
            s_start = head_top + head_block_h + int(height * 0.028)
            for idx, line in enumerate(sub_lines):
                filters.append(
                    f"drawtext=text='{esc_text(line)}'{fspec}:fontcolor=0xD8A866:fontsize={sub_fs}"
                    f":x=(w-text_w)/2:y={s_start + idx * sub_lh}"
                )
    else:
        kicker = esc_text(raw_kicker)
        headline = esc_text(raw_headline)
        subtitle = esc_text(raw_subtitle)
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
    crossfade_audio: float = 0.0,
    upscale: str = "none",
    lut_path: Path | None = None,
    film_grain: bool = False,
) -> None:
    dur = int(shot["duration_sec"])
    fspec = f":fontfile='{font_arg}'" if font_arg else ""
    is_vertical = height > width

    scale_flags = ":flags=lanczos" if upscale != "none" else ""
    vf = [
        f"scale={width}:{height}:force_original_aspect_ratio=increase{scale_flags}",
        f"crop={width}:{height}",
    ]
    if upscale != "none":
        vf.append("unsharp=5:5:0.4:5:5:0.0")
    vf.extend([f"fps={fps}", "setsar=1"])

    if lut_path is not None:
        vf.append(f"lut3d=file='{escape_filter_path(lut_path)}'")
    if film_grain:
        vf.append("noise=alls=4:allf=t+u")

    hud = shot.get("hud")
    hud_enabled = bool(defaults.get("gameplay_hud_enabled", True)) and not no_hud
    if shot.get("category") == "gameplay" and hud and hud_enabled:
        if is_vertical:
            pad_x = max(24, width // 36)
            pad_top = max(44, height // 40)
            pad_bot = max(180, height // 10)
            box_w = min(430, int(width * 0.52))
            box_h = 84
            rx = width - box_w - pad_x
            ry = pad_top
            bl_w = min(560, width - 2 * pad_x)
            bl_h = 56
            by = height - bl_h - pad_bot
            badge_x = pad_x
            badge_y = pad_top
        else:
            pad = max(16, width // 64)
            pad_x = pad
            box_w = min(430, int(width * 0.34))
            box_h = 84
            rx = width - box_w - pad
            ry = pad
            bl_w = min(560, int(width * 0.46))
            bl_h = 56
            by = height - bl_h - pad
            badge_x = pad
            badge_y = pad

        # Top-right telemetry pill (clock, location, dual ledger)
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
        vf.append(f"drawbox=x={pad_x}:y={by}:w={bl_w}:h={bl_h}:color=0x0C1315@0.74:t=fill")
        vf.append(f"drawbox=x={pad_x}:y={by}:w=3:h={bl_h}:color=0x6FA387@0.95:t=fill")
        if hud.get("status"):
            vf.append(
                f"drawtext=text='{esc_text(hud['status'])}'{fspec}:fontcolor=0xE8F1EC:fontsize=14"
                f":x={pad_x + 14}:y={by + 10}"
            )
        if hud.get("objective"):
            vf.append(
                f"drawtext=text='{esc_text(hud['objective'])}'{fspec}:fontcolor=0xB7C7BE:fontsize=13"
                f":x={pad_x + 14}:y={by + 31}"
            )

        if defaults.get("simulated_gameplay_badge", True):
            vf.append(f"drawbox=x={badge_x}:y={badge_y}:w=210:h=26:color=0x0C1315@0.62:t=fill")
            vf.append(
                f"drawtext=text='SIMULATED GAMEPLAY'{fspec}:fontcolor=0xD8E2DC@0.85:fontsize=12"
                f":x={badge_x + 12}:y={badge_y + 7}"
            )

    vf.append("format=yuv420p")

    # Probe whether source has an audio stream
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(src_mp4)],
        capture_output=True, text=True,
    )
    has_audio = bool(probe.stdout.strip())

    if crossfade_audio > 0.0:
        fade_d = min(crossfade_audio, dur * 0.4)
        fade_out_st = max(0.0, dur - fade_d)
        af = (
            f"aresample=48000,aformat=channel_layouts=stereo,"
            f"afade=t=in:st=0:d={fade_d:.3f}:curve=hsin,"
            f"afade=t=out:st={fade_out_st:.3f}:d={fade_d:.3f}:curve=hsin"
        )
    else:
        fade_out_audio = max(0.0, dur - 0.15)
        af = f"aresample=48000,aformat=channel_layouts=stereo,afade=t=in:st=0:d=0.1,afade=t=out:st={fade_out_audio:.2f}:d=0.15"

    if has_audio:
        cmd = [
            "ffmpeg", "-y", "-i", str(src_mp4),
            "-t", str(dur),
            "-vf", ",".join(vf),
            "-af", af,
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
            "scale=384:216:force_original_aspect_ratio=decrease,"
            "pad=384:216:(ow-iw)/2:(oh-ih)/2:color=0x111518,"
            "drawbox=x=0:y=188:w=384:h=28:color=black@0.75:t=fill,"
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


def generate_srt_for_manifest(manifest_path: Path, srt_path: Path) -> int:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    from extract_subtitles import extract_subtitles

    return extract_subtitles(manifest_path, srt_path, max_chars=42)


def build_subtitle_filter(srt_path: Path, vertical: bool) -> str:
    esc_srt = escape_filter_path(srt_path)
    if vertical:
        force_style = (
            "FontName=Arial,FontSize=13,PrimaryColour=&H00F3EFE4,"
            "OutlineColour=&H00090D0F,BackColour=&H78000000,"
            "BorderStyle=1,Outline=2,Shadow=1,MarginV=48,MarginL=28,MarginR=28,Alignment=2"
        )
    else:
        force_style = (
            "FontName=Arial,FontSize=17,PrimaryColour=&H00F3EFE4,"
            "OutlineColour=&H00090D0F,BackColour=&H64000000,"
            "BorderStyle=1,Outline=2,Shadow=1,MarginV=24,MarginL=36,MarginR=36,Alignment=2"
        )
    return f"subtitles='{esc_srt}':force_style='{force_style}'"


def main() -> int:
    parser = argparse.ArgumentParser(description="Assemble trailer master MP4 from manifest + rendered clips.")
    parser.add_argument("manifest", type=Path, help="Path to manifest.json")
    parser.add_argument("--output", type=Path, default=None, help="Final output MP4 path")
    parser.add_argument("--clips-dir", type=Path, default=None, help="Directory holding <shot_id>.mp4 clips")
    parser.add_argument("--no-hud", action="store_true", help="Disable simulated-gameplay HUD overlays")
    parser.add_argument("--contact-sheet", action="store_true", help="Generate contact-sheet.jpg for visual QC")
    parser.add_argument(
        "--crossfade-audio",
        type=float,
        default=0.0,
        help="Smooth half-sine audio fade duration in seconds at clip boundaries without video sync drift (default: 0.0)",
    )
    parser.add_argument(
        "--auto-subtitles",
        action="store_true",
        help="Extract timed UTF-8 <output>.srt subtitles from manifest dialogue tags",
    )
    parser.add_argument(
        "--burn-subtitles",
        action="store_true",
        help="Burn <output>.srt subtitles into the final master MP4 (auto-extracts if missing)",
    )
    parser.add_argument(
        "--upscale",
        choices=["none", "1080p", "4k"],
        default="none",
        help="Upscale output with Lanczos + subtle unsharp mask (default: none)",
    )
    parser.add_argument("--lut", type=Path, default=None, help="Optional .cube 3D LUT path for color grading")
    parser.add_argument("--film-grain", action="store_true", help="Apply subtle cinema film grain texture")
    parser.add_argument(
        "--vertical",
        action="store_true",
        help="Export a 9:16 (1080x1920) center-cropped social cut with adjusted title-card and HUD geometry",
    )
    args = parser.parse_args()

    if args.crossfade_audio < 0.0:
        print("--crossfade-audio must be >= 0.0", file=sys.stderr)
        return 1

    lut_path: Path | None = None
    if args.lut is not None:
        lut_path = args.lut.resolve()
        if not lut_path.exists():
            print(f"LUT file not found: {lut_path}", file=sys.stderr)
            return 1

    manifest_path = args.manifest.resolve()
    manifest_dir = manifest_path.parent
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    defaults = data.get("defaults", {})
    shots = data.get("shots", [])

    width, height = resolve_target_dimensions(defaults, args.upscale, args.vertical)
    fps = int(defaults.get("fps", 24))
    clips_dir = (args.clips_dir or (manifest_dir / "renders" / "clips")).resolve()
    staged_dir = manifest_dir / "renders" / "staged"
    staged_dir.mkdir(parents=True, exist_ok=True)
    default_name = "trailer-master-vertical.mp4" if args.vertical else "trailer-master.mp4"
    out_mp4 = (args.output or (manifest_dir / "renders" / default_name)).resolve()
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
            normalize_clip(
                src,
                shot,
                defaults,
                staged_path,
                width,
                height,
                fps,
                font_arg,
                args.no_hud,
                crossfade_audio=args.crossfade_audio,
                upscale=args.upscale,
                lut_path=lut_path,
                film_grain=args.film_grain,
            )
            staged_items.append((shot, staged_path))

    if missing:
        print("Missing rendered clips — run render_pipeline.py first:", file=sys.stderr)
        for m in missing:
            print(f"  MISSING: {m}", file=sys.stderr)
        return 1

    srt_path = out_mp4.with_suffix(".srt")
    if args.auto_subtitles or (args.burn_subtitles and not srt_path.exists()):
        cue_count = generate_srt_for_manifest(manifest_path, srt_path)
        print(f"Generated SRT subtitles ({cue_count} cue(s)): {srt_path}")

    concat_list = staged_dir / "concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.as_posix()}'" for _, p in staged_items),
        encoding="utf-8",
    )

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    master_cmd = [
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list),
    ]
    if args.burn_subtitles and srt_path.exists() and srt_path.read_text(encoding="utf-8").strip():
        master_cmd.extend(["-vf", build_subtitle_filter(srt_path, args.vertical)])
    master_cmd.extend([
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart", str(out_mp4),
    ])
    run_ffmpeg(master_cmd, "master concat")
    print(f"Assembled master MP4: {out_mp4} ({width}x{height})")

    if args.contact_sheet:
        sheet_path = out_mp4.with_name(f"{out_mp4.stem}-contact-sheet.jpg")
        build_contact_sheet(staged_items, sheet_path, font_arg)
        print(f"Generated contact sheet: {sheet_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
