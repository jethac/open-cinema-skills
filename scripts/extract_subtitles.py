#!/usr/bin/env python3
"""Extract timed UTF-8 SRT subtitles from MiniMax H3 <d>[Lang] ...</d> dialogue tags in a manifest.json."""

from __future__ import annotations

import argparse
import json
import re
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

SHOT_MARKER_RE = re.compile(
    r"\[Shot\s+(\d+)\](?:\s+At\s+(\d{2}):(\d{2}(?:\.\d{1,3})?))?",
    re.IGNORECASE,
)
DIALOGUE_RE = re.compile(r"<d>(?:\[([^\]]+)\]\s*)?(.*?)</d>", re.DOTALL)


@dataclass(frozen=True)
class SubtitleCue:
    index: int
    start_sec: float
    end_sec: float
    text: str
    shot_id: str


def format_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def extract_timeline_body(prompt: str) -> str:
    body = prompt
    for marker in ("integrated_multimodal_description:", "detailed_description:"):
        if marker in body:
            body = body.split(marker, 1)[1]
            break
    for stop_marker in ("overall_soundscape:", "non_diegetic_music:"):
        if stop_marker in body:
            body = body.split(stop_marker, 1)[0]
    return body


def split_shot_spans(prompt: str, duration_sec: float) -> list[tuple[float, float, str]]:
    """Split a clip prompt into (local_start, local_end, text) spans bounded by [0.0, duration_sec]."""
    body = extract_timeline_body(prompt)
    matches = list(SHOT_MARKER_RE.finditer(body))
    if not matches:
        return [(0.0, duration_sec, body)]

    starts: list[float] = []
    for idx, match in enumerate(matches):
        if idx == 0 or match.group(2) is None:
            t = 0.0 if idx == 0 else starts[-1]
        else:
            mins = int(match.group(2))
            secs = float(match.group(3))
            t = mins * 60.0 + secs
            t = max(starts[-1], min(duration_sec, t))
        starts.append(t)

    spans: list[tuple[float, float, str]] = []
    for idx, match in enumerate(matches):
        seg_start = match.end()
        seg_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
        local_start = starts[idx]
        local_end = starts[idx + 1] if idx + 1 < len(starts) else duration_sec
        spans.append((local_start, local_end, body[seg_start:seg_end]))
    return spans


def wrap_subtitle_lines(text: str, max_chars: int = 42) -> str:
    """Wrap cue text cleanly at <= max_chars per line, balancing 2-line captions when possible."""
    clean = " ".join(text.split())
    if not clean or max_chars <= 0:
        return clean
    if len(clean) <= max_chars:
        return clean

    words = clean.split(" ")
    if len(words) > 1 and len(clean) <= max_chars * 2:
        best_split: int | None = None
        best_score = float("inf")
        midpoint = len(clean) / 2.0
        for i in range(1, len(words)):
            left = " ".join(words[:i])
            right = " ".join(words[i:])
            if len(left) <= max_chars and len(right) <= max_chars:
                balance_penalty = abs(len(left) - midpoint)
                punct_bonus = -10.0 if left[-1] in ".?!,;:-" else 0.0
                score = balance_penalty + punct_bonus
                if score < best_score:
                    best_score = score
                    best_split = i
        if best_split is not None:
            return " ".join(words[:best_split]) + "\n" + " ".join(words[best_split:])

    wrapped = textwrap.wrap(
        clean,
        width=max_chars,
        break_long_words=True,
        break_on_hyphens=True,
    )
    return "\n".join(wrapped)


def allocate_cues_in_span(
    span_start: float,
    span_end: float,
    lines: list[str],
    t_offset: float,
    max_chars: int,
    shot_id: str,
    start_index: int,
) -> list[SubtitleCue]:
    span = span_end - span_start
    if not lines or span <= 0.1:
        return []

    lead_in = min(0.20, span * 0.08) if span >= 1.5 else 0.0
    tail_pad = min(0.10, span * 0.04) if span >= 1.5 else 0.0
    avail_start = span_start + lead_in
    avail_end = max(avail_start + 0.1, span_end - tail_pad)
    avail = avail_end - avail_start

    cues: list[SubtitleCue] = []
    if len(lines) == 1:
        line = lines[0]
        words = max(1, len(line.split()))
        ideal_dur = max(1.2, words / 2.5 + 0.35)
        cue_dur = min(avail, ideal_dur)
        cue_start = avail_start
        cue_end = min(span_end, cue_start + cue_dur)
        cues.append(
            SubtitleCue(
                index=start_index,
                start_sec=t_offset + cue_start,
                end_sec=t_offset + cue_end,
                text=wrap_subtitle_lines(line, max_chars),
                shot_id=shot_id,
            )
        )
        return cues

    gap = min(0.08, avail / (len(lines) * 4.0))
    usable = max(0.1 * len(lines), avail - gap * (len(lines) - 1))
    weights = [max(1, len(line.split())) for line in lines]
    total_weight = sum(weights)

    cursor = avail_start
    for idx, (line, weight) in enumerate(zip(lines, weights)):
        alloc = usable * (weight / total_weight)
        cue_start = cursor
        cue_end = min(span_end, cue_start + alloc)
        if cue_end <= cue_start:
            cue_end = min(span_end, cue_start + 0.05)
        cues.append(
            SubtitleCue(
                index=start_index + idx,
                start_sec=t_offset + cue_start,
                end_sec=t_offset + cue_end,
                text=wrap_subtitle_lines(line, max_chars),
                shot_id=shot_id,
            )
        )
        cursor = cue_end + gap

    return cues


def extract_cues_from_manifest(manifest_path: Path, max_chars: int = 42) -> list[SubtitleCue]:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    shots = data.get("shots", [])

    cues: list[SubtitleCue] = []
    t_offset = 0.0
    next_index = 1

    for shot in shots:
        dur = float(shot.get("duration_sec", 0))
        if dur <= 0:
            continue

        sid = str(shot.get("id", ""))
        prompt = shot.get("prompt") or ""
        if shot.get("category") != "title_card" and prompt:
            for span_start, span_end, span_text in split_shot_spans(prompt, dur):
                lines = [
                    " ".join(match.group(2).split())
                    for match in DIALOGUE_RE.finditer(span_text)
                    if match.group(2) and match.group(2).strip()
                ]
                new_cues = allocate_cues_in_span(
                    span_start=span_start,
                    span_end=span_end,
                    lines=lines,
                    t_offset=t_offset,
                    max_chars=max_chars,
                    shot_id=sid,
                    start_index=next_index,
                )
                cues.extend(new_cues)
                next_index += len(new_cues)

        t_offset += dur

    return cues


def write_srt(cues: list[SubtitleCue], output_path: Path) -> None:
    blocks: list[str] = []
    for cue in cues:
        start_tc = format_srt_time(cue.start_sec)
        end_tc = format_srt_time(cue.end_sec)
        blocks.append(f"{cue.index}\n{start_tc} --> {end_tc}\n{cue.text}")
    content = "\n\n".join(blocks) + ("\n" if blocks else "")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")


def extract_subtitles(manifest_path: Path, output_path: Path, max_chars: int = 42) -> int:
    cues = extract_cues_from_manifest(manifest_path, max_chars=max_chars)
    write_srt(cues, output_path)
    return len(cues)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract timed UTF-8 SRT subtitles from MiniMax H3 <d>[Lang] ...</d> lines in manifest.json."
    )
    parser.add_argument("manifest", type=Path, help="Path to manifest.json")
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output .srt path (defaults to <manifest>.srt)",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=42,
        help="Maximum characters per subtitle line (default: 42)",
    )
    args = parser.parse_args()

    manifest_path = args.manifest.resolve()
    if not manifest_path.exists():
        print(f"Manifest not found: {manifest_path}", file=sys.stderr)
        return 1

    out_srt = (args.output or manifest_path.with_suffix(".srt")).resolve()
    count = extract_subtitles(manifest_path, out_srt, max_chars=args.max_chars)
    print(f"Extracted {count} subtitle cue(s) -> {out_srt}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
