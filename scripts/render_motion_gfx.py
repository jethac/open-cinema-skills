#!/usr/bin/env python3
"""Code-to-motion graphics generator (kinetic titles, lower-thirds, HUD callouts, and composites)."""

from __future__ import annotations

import argparse
import html
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

THEMES: dict[str, dict[str, str]] = {
    "amber": {
        "text": "0xF3EFE4",
        "accent": "0xE9C46A",
        "muted": "0x9CB3A6",
        "panel": "0x0B1012@0.86",
        "bg": "0x0B1012",
        "css_text": "#F3EFE4",
        "css_accent": "#E9C46A",
        "css_muted": "#9CB3A6",
        "css_bg": "#0B1012",
    },
    "cyan": {
        "text": "0xE8F7FF",
        "accent": "0x38BDF8",
        "muted": "0x94A3B8",
        "panel": "0x08121C@0.86",
        "bg": "0x08121C",
        "css_text": "#E8F7FF",
        "css_accent": "#38BDF8",
        "css_muted": "#94A3B8",
        "css_bg": "#08121C",
    },
    "emerald": {
        "text": "0xECFDF5",
        "accent": "0x34D399",
        "muted": "0xA7F3D0",
        "panel": "0x061410@0.86",
        "bg": "0x061410",
        "css_text": "#ECFDF5",
        "css_accent": "#34D399",
        "css_muted": "#A7F3D0",
        "css_bg": "#061410",
    },
    "noir": {
        "text": "0xF8FAFC",
        "accent": "0xE11D48",
        "muted": "0x94A3B8",
        "panel": "0x0A0A0C@0.90",
        "bg": "0x0A0A0C",
        "css_text": "#F8FAFC",
        "css_accent": "#E11D48",
        "css_muted": "#94A3B8",
        "css_bg": "#0A0A0C",
    },
}


def find_font_file() -> str:
    candidates = [
        "C:/Windows/Fonts/consola.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/Menlo.ttc",
    ]
    for c in candidates:
        if Path(c).exists():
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


def parse_size(size_str: str) -> tuple[int, int]:
    parts = size_str.lower().split("x")
    if len(parts) != 2:
        raise ValueError(f"Invalid --size '{size_str}', expected WxH (e.g. 1280x720).")
    return int(parts[0]), int(parts[1])


def execute_or_dry_run(cmd: list[str], dry_run: bool, label: str) -> int:
    printable = " ".join(shlex.quote(c) for c in cmd)
    if dry_run:
        print(f"[dry-run:{label}] {printable}")
        return 0
    if not shutil.which("ffmpeg"):
        print("Error: ffmpeg not found on PATH.", file=sys.stderr)
        return 1
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print(f"ffmpeg failed during {label}:\n{proc.stderr[-1500:]}", file=sys.stderr)
        return proc.returncode
    return 0


def output_encoding_args(transparent: bool, out_path: Path) -> list[str]:
    if transparent or out_path.suffix.lower() == ".mov":
        return ["-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le"]
    return ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]


def render_kinetic_html(
    kicker: str,
    headline: str,
    subtitle: str,
    theme: dict[str, str],
    width: int,
    height: int,
    duration: float,
    transparent: bool,
) -> str:
    bg_css = "transparent" if transparent else theme["css_bg"]
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {width}px;
    height: {height}px;
    overflow: hidden;
    background: {bg_css};
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, sans-serif;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .stage {{
    text-align: center;
    padding: 40px;
    animation: fadeOut 0.4s ease forwards {max(0.2, duration - 0.45):.2f}s;
  }}
  .kicker {{
    font-size: {max(14, height // 42)}px;
    letter-spacing: 0.22em;
    text-transform: uppercase;
    color: {theme["css_muted"]};
    margin-bottom: 14px;
    opacity: 0;
    transform: translateY(14px);
    animation: riseIn 0.45s cubic-bezier(0.2, 0.8, 0.2, 1) forwards 0.1s;
  }}
  .headline {{
    font-size: {max(36, height // 11)}px;
    font-weight: 800;
    letter-spacing: 0.04em;
    color: {theme["css_text"]};
    opacity: 0;
    transform: translateY(22px);
    animation: riseIn 0.5s cubic-bezier(0.2, 0.8, 0.2, 1) forwards 0.22s;
  }}
  .rule {{
    width: 0;
    height: 3px;
    background: {theme["css_accent"]};
    margin: 18px auto;
    animation: expandRule 0.45s ease forwards 0.35s;
  }}
  .subtitle {{
    font-size: {max(14, height // 38)}px;
    letter-spacing: 0.12em;
    color: {theme["css_accent"]};
    opacity: 0;
    transform: translateY(10px);
    animation: riseIn 0.45s ease forwards 0.42s;
  }}
  @keyframes riseIn {{
    to {{ opacity: 1; transform: translateY(0); }}
  }}
  @keyframes expandRule {{
    to {{ width: {max(120, width // 6)}px; }}
  }}
  @keyframes fadeOut {{
    to {{ opacity: 0; }}
  }}
</style>
</head>
<body>
  <div class="stage">
    <div class="kicker">{html.escape(kicker)}</div>
    <div class="headline">{html.escape(headline)}</div>
    <div class="rule"></div>
    <div class="subtitle">{html.escape(subtitle)}</div>
  </div>
</body>
</html>
"""


def capture_html_to_video(
    html_text: str,
    out_path: Path,
    width: int,
    height: int,
    fps: int,
    duration: float,
    transparent: bool,
    dry_run: bool,
) -> int:
    total_frames = max(1, int(round(duration * fps)))
    if dry_run:
        enc = " ".join(output_encoding_args(transparent, out_path))
        print(
            f"[dry-run:html-capture] Playwright {width}x{height} @ {fps}fps ({total_frames} frames) "
            f"-> ffmpeg -framerate {fps} -i frame_%05d.png {enc} {shlex.quote(str(out_path))}"
        )
        return 0

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Error: Playwright is required for --renderer html video output.", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory(prefix="motion_gfx_") as tmpdir:
        tmp = Path(tmpdir)
        html_file = tmp / "slate.html"
        html_file.write_text(html_text, encoding="utf-8")
        frame_ms = 1000.0 / fps

        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": width, "height": height})
            page.goto(html_file.resolve().as_uri())
            for i in range(total_frames):
                page.screenshot(path=str(tmp / f"frame_{i:05d}.png"), omit_background=transparent)
                page.wait_for_timeout(frame_ms)
            browser.close()

        cmd = [
            "ffmpeg", "-y",
            "-framerate", str(fps),
            "-i", str(tmp / "frame_%05d.png"),
            *output_encoding_args(transparent, out_path),
            str(out_path),
        ]
        return execute_or_dry_run(cmd, dry_run=False, label="html-encode")


def handle_kinetic_title(args: argparse.Namespace) -> int:
    theme = THEMES[args.theme]
    w, h = parse_size(args.size)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if args.renderer == "html":
        html_doc = render_kinetic_html(
            kicker=args.kicker,
            headline=args.headline,
            subtitle=args.subtitle,
            theme=theme,
            width=w,
            height=h,
            duration=args.duration,
            transparent=args.transparent,
        )
        if out_path.suffix.lower() == ".html":
            if args.dry_run:
                print(f"[dry-run:kinetic-html] Would write {out_path}")
                return 0
            out_path.write_text(html_doc, encoding="utf-8")
            print(f"Wrote kinetic HTML slate: {out_path}")
            return 0
        return capture_html_to_video(
            html_text=html_doc,
            out_path=out_path,
            width=w,
            height=h,
            fps=args.fps,
            duration=args.duration,
            transparent=args.transparent,
            dry_run=args.dry_run,
        )

    font_arg = find_font_file()
    fspec = f":fontfile='{font_arg}'" if font_arg else ""
    fade_out_start = max(0.2, args.duration - 0.4)

    bg_color = "black@0.0" if args.transparent else theme["bg"]
    pix_fmt = "yuva420p" if args.transparent else "yuv420p"

    head_fs = max(36, h // 11)
    kicker_fs = max(16, h // 38)
    sub_fs = max(16, h // 36)
    rule_w = max(140, w // 6)

    filters = [f"format={pix_fmt}"]
    if args.kicker:
        filters.append(
            f"drawtext=text='{esc_text(args.kicker)}'{fspec}:fontcolor={theme['muted']}:fontsize={kicker_fs}"
            f":x=(w-text_w)/2:y='(h/2)-{h // 7}+14*(1-min(1\\,t/0.40))'"
        )
    filters.append(
        f"drawtext=text='{esc_text(args.headline)}'{fspec}:fontcolor={theme['text']}:fontsize={head_fs}"
        f":x=(w-text_w)/2:y='(h-text_h)/2-{h // 24}+20*(1-min(1\\,t/0.45))'"
    )
    filters.append(
        f"drawbox=x=(iw-{rule_w})/2:y=(ih/2)+{h // 24}:w={rule_w}:h=3:color={theme['accent']}:t=fill"
    )
    if args.subtitle:
        filters.append(
            f"drawtext=text='{esc_text(args.subtitle)}'{fspec}:fontcolor={theme['accent']}:fontsize={sub_fs}"
            f":x=(w-text_w)/2:y=(h/2)+{h // 12}"
        )
    filters.append(f"fade=t=in:st=0:d=0.35:alpha={1 if args.transparent else 0}")
    filters.append(f"fade=t=out:st={fade_out_start:.2f}:d=0.35:alpha={1 if args.transparent else 0}")

    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", f"color=c={bg_color}:s={w}x{h}:r={args.fps}:d={args.duration}",
        "-vf", ",".join(filters),
        *output_encoding_args(args.transparent, out_path),
        str(out_path),
    ]
    return execute_or_dry_run(cmd, args.dry_run, "kinetic-title")


def handle_lower_third(args: argparse.Namespace) -> int:
    theme = THEMES[args.theme]
    w, h = parse_size(args.size)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    font_arg = find_font_file()
    fspec = f":fontfile='{font_arg}'" if font_arg else ""

    box_x = int(w * 0.06)
    box_y = int(h * 0.78)
    box_w = int(w * 0.44)
    box_h = int(h * 0.13)
    bar_w = max(6, int(w * 0.005))
    name_fs = max(22, h // 28)
    title_fs = max(14, h // 44)
    fade_out = max(0.2, args.duration - 0.35)
    enable_expr = f"between(t\\,0.15\\,{args.duration:.2f})"

    filters = [
        f"drawbox=x={box_x}:y={box_y}:w={box_w}:h={box_h}:color={theme['panel']}:t=fill:enable='{enable_expr}'",
        f"drawbox=x={box_x}:y={box_y}:w={bar_w}:h={box_h}:color={theme['accent']}:t=fill:enable='{enable_expr}'",
        (
            f"drawtext=text='{esc_text(args.name)}'{fspec}:fontcolor={theme['text']}:fontsize={name_fs}"
            f":x={box_x + bar_w + 18}:y={box_y + int(box_h * 0.18)}:enable='{enable_expr}'"
        ),
    ]
    if args.title:
        filters.append(
            f"drawtext=text='{esc_text(args.title)}'{fspec}:fontcolor={theme['accent']}:fontsize={title_fs}"
            f":x={box_x + bar_w + 18}:y={box_y + int(box_h * 0.58)}:enable='{enable_expr}'"
        )

    if args.input_video:
        cmd = [
            "ffmpeg", "-y",
            "-i", str(args.input_video),
            "-vf", ",".join(filters),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "copy",
            str(out_path),
        ]
    else:
        bg_color = "black@0.0" if args.transparent else theme["bg"]
        pix_fmt = "yuva420p" if args.transparent else "yuv420p"
        standalone_filters = [
            f"format={pix_fmt}",
            *filters,
            f"fade=t=in:st=0:d=0.30:alpha={1 if args.transparent else 0}",
            f"fade=t=out:st={fade_out:.2f}:d=0.30:alpha={1 if args.transparent else 0}",
        ]
        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi",
            "-i", f"color=c={bg_color}:s={w}x{h}:r={args.fps}:d={args.duration}",
            "-vf", ",".join(standalone_filters),
            *output_encoding_args(args.transparent, out_path),
            str(out_path),
        ]
    return execute_or_dry_run(cmd, args.dry_run, "lower-third")


def handle_callout_hud(args: argparse.Namespace) -> int:
    theme = THEMES[args.theme]
    w, h = parse_size(args.size)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    font_arg = find_font_file()
    fspec = f":fontfile='{font_arg}'" if font_arg else ""

    box_w = int(w * 0.25)
    box_h = int(h * 0.14)
    margin_x = int(w * 0.04)
    margin_y = int(h * 0.05)

    pos_map = {
        "top-left": (margin_x, margin_y),
        "top-right": (w - box_w - margin_x, margin_y),
        "bottom-left": (margin_x, h - box_h - margin_y),
        "bottom-right": (w - box_w - margin_x, h - box_h - margin_y),
    }
    bx, by = pos_map[args.position]

    lbl_fs = max(12, h // 52)
    val_fs = max(24, h // 24)
    met_fs = max(12, h // 52)
    enable_expr = f"between(t\\,0.10\\,{args.duration:.2f})"

    filters = [
        f"drawbox=x={bx}:y={by}:w={box_w}:h={box_h}:color={theme['panel']}:t=fill:enable='{enable_expr}'",
        f"drawbox=x={bx}:y={by}:w={box_w}:h=3:color={theme['accent']}:t=fill:enable='{enable_expr}'",
        (
            f"drawtext=text='{esc_text(args.label)}'{fspec}:fontcolor={theme['muted']}:fontsize={lbl_fs}"
            f":x={bx + 14}:y={by + 12}:enable='{enable_expr}'"
        ),
        (
            f"drawtext=text='{esc_text(args.value)}'{fspec}:fontcolor={theme['text']}:fontsize={val_fs}"
            f":x={bx + 14}:y={by + 14 + lbl_fs + 6}:enable='{enable_expr}'"
        ),
    ]
    if args.metric:
        filters.append(
            f"drawtext=text='{esc_text(args.metric)}'{fspec}:fontcolor={theme['accent']}:fontsize={met_fs}"
            f":x={bx + 14}:y={by + box_h - met_fs - 10}:enable='{enable_expr}'"
        )

    if args.input_video:
        cmd = [
            "ffmpeg", "-y",
            "-i", str(args.input_video),
            "-vf", ",".join(filters),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "copy",
            str(out_path),
        ]
    else:
        bg_color = "black@0.0" if args.transparent else theme["bg"]
        pix_fmt = "yuva420p" if args.transparent else "yuv420p"
        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi",
            "-i", f"color=c={bg_color}:s={w}x{h}:r={args.fps}:d={args.duration}",
            "-vf", ",".join([f"format={pix_fmt}", *filters]),
            *output_encoding_args(args.transparent, out_path),
            str(out_path),
        ]
    return execute_or_dry_run(cmd, args.dry_run, "callout-hud")


def handle_composite(args: argparse.Namespace) -> int:
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    start = max(0.0, float(args.start))
    opacity = max(0.0, min(1.0, float(args.opacity)))
    enable_clause = (
        f"between(t\\,{start:.3f}\\,{float(args.end):.3f})"
        if args.end is not None
        else f"gte(t\\,{start:.3f})"
    )

    if args.blend == "normal":
        filter_complex = (
            f"[1:v]setpts=PTS-STARTPTS+{start:.3f}/TB,format=yuva420p,"
            f"colorchannelmixer=aa={opacity:.3f}[ov];"
            f"[0:v][ov]overlay=0:0:eof_action=pass:enable='{enable_clause}'[outv]"
        )
    else:
        filter_complex = (
            f"[1:v]setpts=PTS-STARTPTS+{start:.3f}/TB,format=yuva420p[ov];"
            f"[0:v][ov]blend=all_mode={args.blend}:all_opacity={opacity:.3f}:enable='{enable_clause}'[outv]"
        )

    cmd = [
        "ffmpeg", "-y",
        "-i", str(args.base_video),
        "-i", str(args.overlay),
        "-filter_complex", filter_complex,
        "-map", "[outv]",
        "-map", "0:a?",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "copy",
        str(out_path),
    ]
    return execute_or_dry_run(cmd, args.dry_run, "composite")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Open code-to-motion graphics renderer (kinetic titles, lower-thirds, HUD callouts, composites)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common_flags(p: argparse.ArgumentParser, with_input: bool = False) -> None:
        p.add_argument("--theme", choices=sorted(THEMES.keys()), default="amber", help="Color theme")
        p.add_argument("--duration", type=float, default=4.0, help="Clip duration in seconds")
        p.add_argument("--size", default="1280x720", help="Canvas WxH (default: 1280x720)")
        p.add_argument("--fps", type=int, default=24, help="Frame rate (default: 24)")
        if with_input:
            p.add_argument("--input-video", help="Optional base video to composite directly onto")
        p.add_argument("--transparent", action="store_true", help="Render with alpha channel (ProRes 4444 / HTML)")
        p.add_argument("--output", required=True, help="Output file path")
        p.add_argument("--dry-run", action="store_true", help="Print ffmpeg command without executing")

    p_kt = sub.add_parser("kinetic-title", help="Render animated kinetic typography card or HTML slate")
    p_kt.add_argument("--kicker", default="", help="Small eyebrow text above headline")
    p_kt.add_argument("--headline", required=True, help="Main display headline")
    p_kt.add_argument("--subtitle", default="", help="Subtitle below accent rule")
    p_kt.add_argument("--renderer", choices=["ffmpeg", "html"], default="ffmpeg", help="Rendering backend")
    add_common_flags(p_kt, with_input=False)
    p_kt.set_defaults(func=handle_kinetic_title)

    p_lt = sub.add_parser("lower-third", help="Render broadcast/documentary lower-third bar")
    p_lt.add_argument("--name", required=True, help="Primary name")
    p_lt.add_argument("--title", default="", help="Secondary role/title line")
    add_common_flags(p_lt, with_input=True)
    p_lt.set_defaults(func=handle_lower_third)

    p_hud = sub.add_parser("callout-hud", help="Render telemetry/data HUD callout box")
    p_hud.add_argument("--label", required=True, help="Top label")
    p_hud.add_argument("--value", required=True, help="Primary readout value")
    p_hud.add_argument("--metric", default="", help="Optional bottom metric/delta")
    p_hud.add_argument(
        "--position",
        choices=["top-left", "top-right", "bottom-left", "bottom-right"],
        default="top-right",
        help="Corner placement",
    )
    add_common_flags(p_hud, with_input=True)
    p_hud.set_defaults(func=handle_callout_hud)

    p_comp = sub.add_parser("composite", help="Composite a motion overlay onto a base video")
    p_comp.add_argument("--base-video", required=True, help="Base video file")
    p_comp.add_argument("--overlay", required=True, help="Overlay video/image file")
    p_comp.add_argument("--start", type=float, default=0.0, help="Start timestamp in seconds")
    p_comp.add_argument("--end", type=float, default=None, help="End timestamp in seconds")
    p_comp.add_argument("--opacity", type=float, default=1.0, help="Overlay opacity 0.0..1.0")
    p_comp.add_argument(
        "--blend",
        choices=["normal", "screen", "addition", "overlay"],
        default="normal",
        help="Blend mode",
    )
    p_comp.add_argument("--output", required=True, help="Output MP4 path")
    p_comp.add_argument("--dry-run", action="store_true", help="Print ffmpeg command without executing")
    p_comp.set_defaults(func=handle_composite)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
