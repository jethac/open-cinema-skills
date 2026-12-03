#!/usr/bin/env python3
"""Offline end-to-end smoke test for validate_manifest, render_pipeline --dry-run, and assemble_trailer."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="open_cinema_smoke_"))
    try:
        clips_dir = work / "renders" / "clips"
        clips_dir.mkdir(parents=True, exist_ok=True)
        anchor = work / "plate.png"

        # Create dummy anchor plate + 2 synthetic clips (gameplay + cinematic)
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=0x1E312B:s=1280x720:d=1", "-frames:v", "1", str(anchor)],
            check=True, capture_output=True,
        )
        for sid, color, dur, freq in (("s01", "0x1A2A24", 10, 220), ("s02", "0x2B2118", 5, 330)):
            subprocess.run(
                [
                    "ffmpeg", "-y",
                    "-f", "lavfi", "-i", f"color=c={color}:s=1280x720:r=24:d={dur}",
                    "-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=48000:duration={dur}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(clips_dir / f"{sid}.mp4"),
                ],
                check=True, capture_output=True,
            )

        manifest = {
            "project": "Smoke Test Trailer",
            "target_duration_sec": 18,
            "min_gameplay_ratio": 0.50,
            "defaults": {
                "model": "minimax-h3",
                "resolution": "768p",
                "aspect_ratio": "16:9",
                "fps": 24,
                "output_size": "1280x720",
                "gameplay_hud_enabled": True,
                "simulated_gameplay_badge": True,
            },
            "assets": {"plate_farm": "plate.png"},
            "shots": [
                {
                    "id": "s01",
                    "act": 1,
                    "title": "Farm Gameplay",
                    "category": "gameplay",
                    "duration_sec": 10,
                    "mode": "i2va",
                    "first_frame": "plate_farm",
                    "hud": {
                        "day_time": "SPRING DAY 01  06:15 AM  RAIN",
                        "location": "TEST FARMSTEAD",
                        "clean_cash": "$500",
                        "offbook_cash": "$0",
                        "status": "STAMINA 95%  |  HOE EQUIPPED",
                        "objective": "Clear weeds and plant seeds",
                    },
                    "prompt": (
                        "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n\n"
                        "integrated_multimodal_description: [Shot 1] Elevated three-quarter isometric tracking shot following a farmer in a damp flannel jacket watering dark soil rows with small amplitude at slow speed. [Shot 2] At 00:05.500, the camera cuts to a wider elevated isometric view as rain ripples across a cedar creek.\n\n"
                        "overall_soundscape: Steady soft rain on leaves and gravel, wet boot steps in mud, gentle splash of water from a metal watering can.\n\n"
                        "non_diegetic_music: Sparse acoustic steel-string guitar arpeggios over a warm low cello drone."
                    ),
                },
                {
                    "id": "s02",
                    "act": 1,
                    "title": "Diner Dialogue",
                    "category": "cinematic",
                    "duration_sec": 5,
                    "mode": "t2va",
                    "prompt": (
                        "integrated_multimodal_description: [Shot 1] Intimate 50mm over-the-shoulder dolly push-in with small amplitude at slow speed inside a warm tungsten diner booth. A quiet veteran with a weathered baritone (S1) sets down his mug and says <d>[English] Just passing through.</d>\n\n"
                        "overall_soundscape: Soft rain tapping on diner glass, low refrigerator hum, ceramic mug clinking softly against laminate.\n\n"
                        "non_diegetic_music: N/A"
                    ),
                },
                {
                    "id": "s03",
                    "act": 1,
                    "title": "Title Lockup",
                    "category": "title_card",
                    "duration_sec": 3,
                    "mode": "local",
                    "title_card": {
                        "kicker": "SMOKE TEST",
                        "headline": "OPEN CINEMA SKILLS",
                        "subtitle": "PIPELINE VERIFIED",
                    },
                },
            ],
        }
        manifest_path = work / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        # 1. Validate manifest
        subprocess.run([sys.executable, str(SCRIPTS_DIR / "validate_manifest.py"), str(manifest_path)], check=True)
        # 2. Dry-run renderer
        subprocess.run([sys.executable, str(SCRIPTS_DIR / "render_pipeline.py"), str(manifest_path), "--dry-run"], check=True)
        # 3. Assemble master + contact sheet
        out_mp4 = work / "renders" / "smoke-master.mp4"
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "assemble_trailer.py"),
                str(manifest_path), "--output", str(out_mp4), "--contact-sheet",
            ],
            check=True,
        )

        # 4. Probe assembled master
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(out_mp4)],
            check=True, capture_output=True, text=True,
        )
        dur = float(probe.stdout.strip())
        sheet = out_mp4.with_name("smoke-master-contact-sheet.jpg")
        assert 17.5 <= dur <= 18.5, f"Unexpected master duration: {dur}"
        assert sheet.exists() and sheet.stat().st_size > 1000, "Contact sheet missing or empty"
        print(f"\nSMOKE TEST PASS: master={dur:.2f}s, contact_sheet={sheet.stat().st_size} bytes")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
