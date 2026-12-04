#!/usr/bin/env python3
"""Validate a production manifest.json against structural quotas and MiniMax H3 invariants."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

# MiniMax H3 shot-budget ceiling P(D) for clip durations 4..15s
SHOT_CEILING = {
    4: 2, 5: 2, 6: 2, 7: 2, 8: 3, 9: 3,
    10: 3, 11: 3, 12: 3, 13: 3, 14: 4, 15: 4,
}

TIMESTAMP_RE = re.compile(r"\[Shot\s+(\d+)\]\s+At\s+(\d{2}):(\d{2}\.\d{3})")
DIALOGUE_RE = re.compile(r"<d>(?:\[[^\]]+\]\s*)?(.*?)</d>", re.DOTALL)
FORBIDDEN_QUALIFIERS = ("medium amplitude", "medium speed")
VALID_CATEGORIES = {"gameplay", "cinematic", "title_card"}
VALID_MODES = {"t2va", "i2va", "fl2va", "l2va", "full-reference", "local"}


def resolve_asset(manifest_dir: Path, assets: dict[str, str], ref: str) -> Path:
    raw = assets.get(ref, ref)
    p = Path(raw)
    if not p.is_absolute():
        p = (manifest_dir / p).resolve()
    return p


def extract_timeline_body(prompt: str) -> str:
    body = prompt
    for marker in ("integrated_multimodal_description:", "detailed_description:"):
        if marker in body:
            body = body.split(marker, 1)[1]
            break
    if "overall_soundscape:" in body:
        body = body.split("overall_soundscape:", 1)[0]
    return body


def parse_shots_and_spans(prompt: str, duration_sec: int) -> tuple[int, list[str]]:
    errors: list[str] = []
    body = extract_timeline_body(prompt)
    shot_headers = re.findall(r"\[Shot\s+(\d+)\]", body)
    if not shot_headers:
        return 0, ["Missing [Shot 1] marker in timeline body."]

    nums = [int(n) for n in shot_headers]
    expected = list(range(1, len(nums) + 1))
    if nums != expected:
        errors.append(f"Non-sequential shot markers: found {nums}, expected {expected}.")

    if re.search(r"\[Shot\s+1\]\s+At\s+\d{2}:", body):
        errors.append("[Shot 1] must not have a timestamp.")

    cuts: list[float] = [0.0]
    for m in TIMESTAMP_RE.finditer(body):
        shot_num = int(m.group(1))
        mins = int(m.group(2))
        secs = float(m.group(3))
        t = mins * 60.0 + secs
        if shot_num == 1:
            errors.append("[Shot 1] must not carry an 'At 00:...' timestamp.")
        if t <= cuts[-1]:
            errors.append(f"[Shot {shot_num}] timestamp {t:.3f}s is not strictly increasing.")
        if t >= duration_sec:
            errors.append(f"[Shot {shot_num}] timestamp {t:.3f}s exceeds clip duration {duration_sec}s.")
        cuts.append(t)

    if len(nums) > 1 and len(cuts) != len(nums):
        errors.append(
            f"Found {len(nums)} shot markers but only {len(cuts) - 1} valid 'At 00:SS.mmm' timestamps for shots 2..N."
        )

    cuts.append(float(duration_sec))
    for idx in range(len(cuts) - 1):
        span = cuts[idx + 1] - cuts[idx]
        if span < 1.95:
            errors.append(f"[Shot {idx + 1}] span is {span:.2f}s (< 2.0s minimum).")

    return len(nums), errors


def validate_manifest(manifest_path: Path, check_files: bool = True) -> tuple[bool, dict]:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_dir = manifest_path.parent
    assets: dict[str, str] = data.get("assets", {})
    shots: list[dict] = data.get("shots", [])

    errors: list[str] = []
    warnings: list[str] = []

    if not shots:
        errors.append("Manifest contains zero shots.")

    seen_ids: set[str] = set()
    totals = {"gameplay": 0, "cinematic": 0, "title_card": 0}
    act_totals: dict[int, dict[str, int]] = {}

    for idx, shot in enumerate(shots):
        sid = shot.get("id", f"index_{idx}")
        if sid in seen_ids:
            errors.append(f"[{sid}] Duplicate shot ID.")

        cat = shot.get("category")
        mode = shot.get("mode")
        dur = shot.get("duration_sec")
        act = int(shot.get("act", 0))

        if cat not in VALID_CATEGORIES:
            errors.append(f"[{sid}] Invalid category '{cat}'. Expected one of {sorted(VALID_CATEGORIES)}.")
        if mode not in VALID_MODES:
            errors.append(f"[{sid}] Invalid mode '{mode}'. Expected one of {sorted(VALID_MODES)}.")
        if not isinstance(dur, int) or dur <= 0:
            errors.append(f"[{sid}] duration_sec must be a positive integer, got {dur!r}.")
            dur = 0

        if cat in totals:
            totals[cat] += dur
            act_totals.setdefault(act, {"gameplay": 0, "cinematic": 0, "title_card": 0})
            act_totals[act][cat] += dur

        chain_from = shot.get("chain_from")
        if chain_from and chain_from not in seen_ids:
            errors.append(f"[{sid}] chain_from='{chain_from}' does not refer to an earlier shot.")

        if cat == "title_card":
            tc = shot.get("title_card") or {}
            if not tc.get("headline"):
                errors.append(f"[{sid}] title_card shot missing title_card.headline.")
            seen_ids.add(sid)
            continue

        # Video-model shot validation (MiniMax H3)
        if dur < 4 or dur > 15:
            errors.append(f"[{sid}] Video clip duration_sec={dur} outside MiniMax H3 range 4..15s.")

        # Reference file checks
        for field in ("first_frame", "last_frame"):
            val = shot.get(field)
            if val and check_files:
                p = resolve_asset(manifest_dir, assets, val)
                if not p.exists():
                    errors.append(f"[{sid}] {field} asset not found: {p}")
        for ref in shot.get("reference_images") or []:
            if check_files:
                p = resolve_asset(manifest_dir, assets, ref)
                if not p.exists():
                    errors.append(f"[{sid}] reference_image asset not found: {p}")
        for ref in shot.get("reference_videos") or []:
            if check_files:
                p = resolve_asset(manifest_dir, assets, ref)
                if not p.exists():
                    errors.append(f"[{sid}] reference_video asset not found: {p}")
        for ref in shot.get("reference_audios") or []:
            if check_files:
                p = resolve_asset(manifest_dir, assets, ref)
                if not p.exists():
                    errors.append(f"[{sid}] reference_audio asset not found: {p}")

        if shot.get("reference_audios"):
            has_visual_anchor = bool(
                shot.get("first_frame")
                or shot.get("last_frame")
                or shot.get("chain_from")
                or (shot.get("reference_images") or [])
                or (shot.get("reference_videos") or [])
            )
            if not has_visual_anchor:
                errors.append(
                    f"[{sid}] reference_audios requires at least one image or video reference "
                    "(audio-only conditioning is invalid)."
                )

        prompt = (shot.get("prompt") or "").strip()
        if not prompt:
            errors.append(f"[{sid}] Empty prompt.")
            seen_ids.add(sid)
            continue

        lower_prompt = prompt.lower()
        for bad in FORBIDDEN_QUALIFIERS:
            if bad in lower_prompt:
                errors.append(f"[{sid}] Forbidden H3 camera qualifier found: '{bad}'. Use small/large and slow/fast.")

        # Schema presence checks
        if mode == "full-reference":
            for sec in (
                "subject_definitions:",
                "summary:",
                "retention_analysis:",
                "detailed_description:",
                "overall_soundscape:",
                "non_diegetic_music:",
            ):
                if sec not in prompt:
                    errors.append(f"[{sid}] full-reference prompt missing section '{sec}'.")
        else:
            for sec in ("integrated_multimodal_description:", "overall_soundscape:", "non_diegetic_music:"):
                if sec not in prompt:
                    errors.append(f"[{sid}] {mode} prompt missing section '{sec}'.")
            if mode == "i2va" and "at 0.00 seconds into the target video" not in prompt:
                errors.append(f"[{sid}] i2va prompt missing exact 0.00-second <Picture 1> alignment line.")
            if mode == "fl2va" and "aligns with the 0.00-second mark" not in prompt:
                errors.append(f"[{sid}] fl2va prompt missing exact FL2VA alignment line.")

        shot_count, shot_errs = parse_shots_and_spans(prompt, dur)
        for e in shot_errs:
            errors.append(f"[{sid}] {e}")

        ceiling = SHOT_CEILING.get(dur, 4)
        if shot_count > ceiling:
            errors.append(f"[{sid}] Shot count {shot_count} exceeds H3 ceiling P({dur})={ceiling}.")

        # Dialogue budget check
        spoken_segments = DIALOGUE_RE.findall(prompt)
        word_count = sum(len(seg.split()) for seg in spoken_segments)
        if word_count > 0:
            usable = max(1.0, dur - 1.5)
            max_words = math.floor(2.5 * usable)
            if word_count > max_words:
                errors.append(
                    f"[{sid}] Dialogue has {word_count} words, exceeding floor(2.5 * {usable:.1f}s)={max_words}."
                )
            if not re.search(r"\(S1\)", prompt):
                warnings.append(f"[{sid}] Dialogue present but speaker ID (S1) not found.")

        seen_ids.add(sid)

    total_sec = sum(totals.values())
    target_sec = data.get("target_duration_sec")
    min_gp_ratio = float(data.get("min_gameplay_ratio", 0.0))
    gp_ratio = (totals["gameplay"] / total_sec) if total_sec > 0 else 0.0

    if target_sec is not None and abs(total_sec - int(target_sec)) > 2:
        errors.append(f"Total duration {total_sec}s differs from target_duration_sec={target_sec}s by >2s.")
    if gp_ratio < min_gp_ratio:
        errors.append(
            f"Simulated gameplay share {gp_ratio * 100:.2f}% ({totals['gameplay']}s/{total_sec}s) "
            f"is below required minimum {min_gp_ratio * 100:.2f}%."
        )

    summary = {
        "project": data.get("project", manifest_path.stem),
        "total_shots": len(shots),
        "video_api_clips": sum(1 for s in shots if s.get("category") != "title_card"),
        "title_cards": sum(1 for s in shots if s.get("category") == "title_card"),
        "total_duration_sec": total_sec,
        "target_duration_sec": target_sec,
        "gameplay_sec": totals["gameplay"],
        "cinematic_sec": totals["cinematic"],
        "title_card_sec": totals["title_card"],
        "gameplay_ratio": round(gp_ratio, 4),
        "min_gameplay_ratio": min_gp_ratio,
        "acts": act_totals,
        "errors": errors,
        "warnings": warnings,
    }
    return len(errors) == 0, summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a cinema/trailer manifest.json.")
    parser.add_argument("manifest", type=Path, help="Path to manifest.json")
    parser.add_argument("--skip-files", action="store_true", help="Skip checking asset files on disk")
    parser.add_argument("--json", action="store_true", help="Print JSON summary")
    args = parser.parse_args()

    ok, summary = validate_manifest(args.manifest.resolve(), check_files=not args.skip_files)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"Project:           {summary['project']}")
        print(f"Total Shots:       {summary['total_shots']} ({summary['video_api_clips']} video API clips, {summary['title_cards']} local title cards)")
        print(f"Total Duration:    {summary['total_duration_sec']}s (target: {summary['target_duration_sec']}s)")
        print(
            f"Gameplay Share:    {summary['gameplay_sec']}s / {summary['total_duration_sec']}s "
            f"({summary['gameplay_ratio'] * 100:.1f}%, min required: {summary['min_gameplay_ratio'] * 100:.1f}%)"
        )
        print(f"Cinematic / Title: {summary['cinematic_sec']}s cinematic + {summary['title_card_sec']}s title cards")
        print("Per-Act Breakdown:")
        for act_num in sorted(summary["acts"]):
            a = summary["acts"][act_num]
            tot = a["gameplay"] + a["cinematic"] + a["title_card"]
            print(f"  Act {act_num}: {tot:3d}s total  (gameplay {a['gameplay']:2d}s | cinematic {a['cinematic']:2d}s | title {a['title_card']:2d}s)")
        if summary["warnings"]:
            print(f"\nWarnings ({len(summary['warnings'])}):")
            for w in summary["warnings"]:
                print(f"  WARN: {w}")
        if summary["errors"]:
            print(f"\nErrors ({len(summary['errors'])}):")
            for e in summary["errors"]:
                print(f"  ERR:  {e}")
        else:
            print("\nRESULT: PASS (0 errors)")

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
