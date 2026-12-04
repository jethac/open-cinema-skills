#!/usr/bin/env python3
"""Offline end-to-end smoke test covering all 6 open-cinema-skills pipeline scripts."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent


def probe_json(path: Path) -> dict:
    out = subprocess.check_output(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration:stream=codec_type,width,height",
            "-of", "json", str(path),
        ],
        text=True,
    )
    return json.loads(out)


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="open_cinema_smoke_"))
    try:
        clips_dir = work / "renders" / "clips"
        clips_dir.mkdir(parents=True, exist_ok=True)
        anchor = work / "plate.png"
        ref_vid = work / "motion_ref.mp4"
        ref_aud = work / "beat_ref.wav"

        # 1. Create synthetic anchor plate, motion video ref, audio ref, and 2 rendered clips
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=0x1E312B:s=1280x720:d=1", "-frames:v", "1", str(anchor)],
            check=True, capture_output=True,
        )
        subprocess.run(
            [
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24:duration=3",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(ref_vid),
            ],
            check=True, capture_output=True,
        )
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=3", str(ref_aud)],
            check=True, capture_output=True,
        )
        for sid, dur, freq in (("s01", 10, 220), ("s02", 5, 330)):
            subprocess.run(
                [
                    "ffmpeg", "-y",
                    "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=24:duration={dur}",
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
            "assets": {
                "plate_farm": "plate.png",
                "motion_ref": "motion_ref.mp4",
                "beat_ref": "beat_ref.wav",
            },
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
                        "location": "NEIGHBOUR'S FARMSTEAD",
                        "clean_cash": "$500",
                        "offbook_cash": "$0",
                        "status": "STAMINA 95%  |  HOE EQUIPPED",
                        "objective": "Clear weeds and plant seeds",
                    },
                    "prompt": (
                        "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n\n"
                        "integrated_multimodal_description: [Shot 1] Continuous unbroken high elevated three-quarter isometric tracking shot following a farmer in a damp flannel jacket watering dark soil rows with small amplitude at slow speed.\n\n"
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
                    "mode": "full-reference",
                    "first_frame": "plate_farm",
                    "reference_videos": ["motion_ref"],
                    "reference_audios": ["beat_ref"],
                    "prompt": (
                        "subject_definitions:\n<Picture 1>: Warm diner booth anchor.\n<Video 1>: Performance motion reference.\n<Audio 1>: Subtle acoustic rhythm bed.\n\n"
                        "summary:\nShort 50mm dialogue beat.\n\n"
                        "retention_analysis:\nPreserve warm tungsten lighting and stillness.\n\n"
                        "detailed_description:\n[Shot 1] Intimate 50mm over-the-shoulder dolly push-in with small amplitude at slow speed inside a warm tungsten diner booth. A quiet veteran with a weathered baritone (S1) sets down his mug and says <d>[English] Just passing through.</d>\n\n"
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

        # 1. Stills generator dry-run
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "generate_stills.py"),
                "--prompt", "Rainy PNW cedar farmhouse at dawn",
                "--output", str(work / "hero.jpg"),
                "--bake-title", "OPEN CINEMA",
                "--bake-subtitle", "NEIGHBOUR'S VALLEY",
                "--dry-run",
            ],
            check=True,
        )
        # 2. Validate manifest (including multimodal video + audio refs)
        subprocess.run([sys.executable, str(SCRIPTS_DIR / "validate_manifest.py"), str(manifest_path)], check=True)
        # 3. Dry-run renderer
        subprocess.run([sys.executable, str(SCRIPTS_DIR / "render_pipeline.py"), str(manifest_path), "--dry-run"], check=True)
        # 4. Automated Shot QC
        qc_dir = work / "renders" / "qc"
        subprocess.run([sys.executable, str(SCRIPTS_DIR / "qc_clips.py"), str(manifest_path), "--out-dir", str(qc_dir)], check=True)
        assert (qc_dir / "qc_report.json").exists(), "qc_report.json missing"
        assert (qc_dir / "s01_strip.jpg").exists(), "s01_strip.jpg missing"
        # 5. Extract SRT subtitles
        srt_path = work / "smoke.srt"
        subprocess.run([sys.executable, str(SCRIPTS_DIR / "extract_subtitles.py"), str(manifest_path), "--output", str(srt_path)], check=True)
        assert "Just passing through." in srt_path.read_text(encoding="utf-8"), "Expected dialogue missing from SRT"
        # 6. Assemble 16:9 1080p master with crossfade, burned subtitles, film grain & contact sheet
        out_mp4 = work / "renders" / "smoke-master.mp4"
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "assemble_trailer.py"),
                str(manifest_path),
                "--output", str(out_mp4),
                "--crossfade-audio", "0.15",
                "--auto-subtitles", "--burn-subtitles",
                "--upscale", "1080p",
                "--film-grain",
                "--contact-sheet",
            ],
            check=True,
        )
        meta16 = probe_json(out_mp4)
        dur16 = float(meta16["format"]["duration"])
        vstream16 = next(s for s in meta16["streams"] if s["codec_type"] == "video")
        assert 17.5 <= dur16 <= 18.5, f"Unexpected 16:9 duration: {dur16}"
        assert (vstream16["width"], vstream16["height"]) == (1920, 1080), f"Expected 1920x1080, got {vstream16}"
        sheet = out_mp4.with_name("smoke-master-contact-sheet.jpg")
        assert sheet.exists() and sheet.stat().st_size > 1000, "Contact sheet missing or empty"

        # 7. Assemble 9:16 vertical social cut
        out_vert = work / "renders" / "smoke-vertical.mp4"
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "assemble_trailer.py"),
                str(manifest_path),
                "--output", str(out_vert),
                "--vertical",
                "--auto-subtitles", "--burn-subtitles",
            ],
            check=True,
        )
        meta9 = probe_json(out_vert)
        vstream9 = next(s for s in meta9["streams"] if s["codec_type"] == "video")
        assert (vstream9["width"], vstream9["height"]) == (1080, 1920), f"Expected 1080x1920, got {vstream9}"

        # 8. TTS dry-run + LoRA dataset prep dry-run + ComfyUI workflow dry-runs
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "generate_tts.py"),
                "--text", "Welcome to Cedar Valley.",
                "--output", str(work / "vo.mp3"),
                "--dry-run",
            ],
            check=True,
        )
        lora_src = work / "lora_photos"
        lora_src.mkdir(parents=True, exist_ok=True)
        shutil.copy(anchor, lora_src / "img01.png")
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR.parent / "skills" / "lora-identity" / "scripts" / "prepare_lora_dataset.py"),
                "--input-dir", str(lora_src),
                "--output-dir", str(work / "lora_out"),
                "--trigger", "testchar",
                "--profile", "dgx-spark-128gb",
                "--dry-run",
            ],
            check=True,
        )
        wf_dir = SCRIPTS_DIR.parent / "skills" / "comfy-postprod" / "workflows"
        for wf in sorted(wf_dir.glob("*.json")):
            subprocess.run(
                [
                    sys.executable, str(SCRIPTS_DIR / "comfy_runner.py"),
                    "--workflow", str(wf),
                    "--input", str(clips_dir / "s01.mp4"),
                    "--output", str(work / f"{wf.stem}_out.mp4"),
                    "--dry-run",
                ],
                check=True,
            )

        # 9. OpenTimelineIO (.otio) export check
        otio_path = work / "smoke.otio"
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "export_otio.py"),
                str(manifest_path),
                "--output", str(otio_path),
            ],
            check=True,
        )
        otio_doc = json.loads(otio_path.read_text(encoding="utf-8"))
        assert otio_doc.get("OTIO_SCHEMA") == "Timeline.1", "Invalid OTIO root schema"
        assert len(otio_doc["tracks"]["children"][0]["children"]) == 3, "Expected 3 V1 clips in OTIO"

        # 10. Open Editing Room offline split -> add-layer -> render --dry-run -> reassemble
        edit_dir = work / "edit_room"
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "editing_room.py"),
                "split", str(out_mp4),
                "--out-dir", str(edit_dir),
                "--threshold", "0.3",
                "--min-shot-sec", "1.5",
            ],
            check=True,
        )
        session_json = edit_dir / "edit_session.json"
        session_data = json.loads(session_json.read_text(encoding="utf-8"))
        first_shot_id = session_data["shots"][0]["id"]
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "editing_room.py"),
                "add-layer", str(session_json),
                "--shot", first_shot_id,
                "--op", "relight",
                "--prompt", "Warm dusk tungsten light",
                "--backend", "comfy",
            ],
            check=True,
        )
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "editing_room.py"),
                "render", str(session_json),
                "--dry-run",
            ],
            check=True,
        )
        reassembled = work / "edit_room_reassembled.mp4"
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "editing_room.py"),
                "reassemble", str(session_json),
                "--output", str(reassembled),
            ],
            check=True,
        )
        assert reassembled.exists() and reassembled.stat().st_size > 10_000, "Editing room reassembly failed"

        # 11. v0.5 checks: plugin.json skills, Resolve & Kdenlive bridges, Storyboard, VFX, Avatar Lipsync, Motion Control, Studio Server
        plugin = json.loads((SCRIPTS_DIR.parent / "plugin.json").read_text(encoding="utf-8"))
        for skill_rel in plugin["skills"]:
            assert (SCRIPTS_DIR.parent / skill_rel / "SKILL.md").exists(), f"Missing SKILL.md: {skill_rel}"

        # DaVinci Resolve mock bridge + Kdenlive native MLT XML bridge
        mock_state = work / "resolve_mock.json"
        subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "resolve_bridge.py"), "status", "--mock", "--mock-state", str(mock_state)],
            check=True,
        )
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "resolve_bridge.py"),
                "generate-at-playhead",
                "--prompt", "Rainy dawn establishing push-in",
                "--duration", "6",
                "--dry-run", "--mock", "--mock-state", str(mock_state),
            ],
            check=True,
        )
        kdenlive_out = work / "smoke.kdenlive"
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "kdenlive_bridge.py"),
                "--manifest", str(manifest_path),
                "--output", str(kdenlive_out),
            ],
            check=True,
        )
        assert kdenlive_out.exists() and "<mlt" in kdenlive_out.read_text(encoding="utf-8"), "Invalid .kdenlive XML"

        # Storyboard Studio HTML board + VFX/Code-to-Motion dry-run
        sb_html = work / "storyboard.html"
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "build_storyboard.py"),
                "--manifest", str(manifest_path),
                "--output", str(sb_html),
            ],
            check=True,
        )
        assert sb_html.exists() and sb_html.stat().st_size > 2_000, "Storyboard HTML too small"
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "render_motion_gfx.py"),
                "kinetic-title",
                "--headline", "OPEN CINEMA",
                "--subtitle", "SMOKE TEST",
                "--output", str(work / "kinetic.mp4"),
                "--dry-run",
            ],
            check=True,
        )

        # Avatar/Lipsync + Motion Control/Recast dry-runs & ComfyUI workflow JSON checks
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "lipsync_pipeline.py"),
                "--portrait", str(anchor),
                "--script", "Testing the open avatar presenter pipeline.",
                "--format", "vlog",
                "--dry-run",
            ],
            check=True,
        )
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "motion_transfer.py"),
                "drive",
                "--character", str(anchor),
                "--motion-video", str(clips_dir / "s01.mp4"),
                "--backend", "comfy",
                "--dry-run",
            ],
            check=True,
        )
        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "motion_transfer.py"),
                "recast",
                "--source-video", str(clips_dir / "s01.mp4"),
                "--target-character", str(anchor),
                "--emit-editing-room-layer",
                "--dry-run",
            ],
            check=True,
        )
        for wf_sub in ("avatar-lipsync", "motion-control"):
            for wf in sorted((SCRIPTS_DIR.parent / "skills" / wf_sub / "workflows").glob("*.json")):
                parsed = json.loads(wf.read_text(encoding="utf-8"))
                assert isinstance(parsed, dict) and parsed, f"Invalid ComfyUI workflow JSON: {wf}"

        # Open Cinema Studio server CLI/UI presence check
        subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "studio_server.py"), "--help"],
            check=True, capture_output=True,
        )
        for ui_file in ("index.html", "studio.css", "studio.js"):
            assert (SCRIPTS_DIR.parent / "ui" / "studio" / ui_file).exists(), f"Missing Studio UI file: {ui_file}"

        # 12. v0.6 checks: FCPXML & FCP7XML export, Angles 2.0, Audio Studio (voice/foley/mix-stems), and Local MCP server
        fcpxml_out = work / "smoke.fcpxml"
        fcp7_out = work / "smoke.xml"
        subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "export_otio.py"), str(manifest_path), "--format", "fcpxml", "--output", str(fcpxml_out)],
            check=True,
        )
        subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "export_otio.py"), str(manifest_path), "--format", "fcp7xml", "--output", str(fcp7_out)],
            check=True,
        )
        assert "<fcpxml" in fcpxml_out.read_text(encoding="utf-8"), "Invalid FCPXML output"
        assert "<xmeml" in fcp7_out.read_text(encoding="utf-8"), "Invalid FCP7XML output"

        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "angles_control.py"),
                "--image", str(anchor),
                "--preset", "three-quarter-right",
                "--backend", "comfy",
                "--dry-run",
            ],
            check=True,
        )
        for wf in sorted((SCRIPTS_DIR.parent / "skills" / "audio-sound-design" / "workflows").glob("*.json")):
            parsed = json.loads(wf.read_text(encoding="utf-8"))
            assert isinstance(parsed, dict) and parsed, f"Invalid audio workflow JSON: {wf}"

        subprocess.run(
            [
                sys.executable, str(SCRIPTS_DIR / "audio_studio.py"),
                "foley",
                "--video", str(clips_dir / "s01.mp4"),
                "--prompt", "Rain on cedar planks",
                "--output", str(work / "foley.wav"),
                "--dry-run",
            ],
            check=True,
        )

        mcp_out = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "mcp_server.py"), "--list-tools"],
            check=True, capture_output=True, text=True,
        )
        mcp_doc = json.loads(mcp_out.stdout)
        mcp_tools = mcp_doc.get("tools", []) if isinstance(mcp_doc, dict) else mcp_doc
        assert isinstance(mcp_tools, list) and len(mcp_tools) >= 10, "Cinema MCP server tool catalog missing"

        print(
            f"\nSMOKE TEST PASS (ALL v0.6 SCRIPTS, {len(plugin['skills'])} SKILLS): "
            f"16:9={vstream16['width']}x{vstream16['height']} ({dur16:.2f}s), "
            f"9:16={vstream9['width']}x{vstream9['height']}, "
            f"otio_clips={len(otio_doc['tracks']['children'][0]['children'])}, "
            f"edit_room_shots={len(session_data['shots'])}, "
            f"mcp_tools={len(mcp_tools)}, "
            f"contact_sheet={sheet.stat().st_size} bytes"
        )
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
