#!/usr/bin/env python3
"""Open Avatar & Lipsync Studio CLI (pure Python 3.11+ stdlib).

Turns a single portrait/character plate + spoken script or audio file into an
expressive talking presenter video across 6 format presets, 7 emotion tags,
and 3 execution backends (native-video, comfy-latentsync, comfy-liveportrait).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
WORKFLOWS_DIR = REPO_ROOT / "skills" / "avatar-lipsync" / "workflows"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import comfy_runner  # noqa: E402
import generate_tts  # noqa: E402

BASE_WPM = 150.0  # 2.5 words/sec baseline conversational cadence


@dataclass(frozen=True)
class FormatPreset:
    name: str
    aspect_ratio: str
    width: int
    height: int
    framing: str
    camera_behavior: str
    gesture_energy: str
    lighting_mood: str
    pacing_note: str
    soundscape: str
    music: str
    liveportrait_delta: float


FORMAT_PRESETS: dict[str, FormatPreset] = {
    "vlog": FormatPreset(
        name="vlog",
        aspect_ratio="9:16",
        width=768,
        height=1344,
        framing="tight chest-up handheld selfie framing at eye level",
        camera_behavior="subtle natural handheld micro-sway with small amplitude and slow speed",
        gesture_energy="animated conversational head nods, natural eyebrow lifts, occasional open-palm emphasis",
        lighting_mood="bright natural window key light with soft fill and crisp catchlights",
        pacing_note="energetic direct-to-lens delivery with crisp breath pauses",
        soundscape="Intimate indoor room tone with subtle clothing rustle and crisp close-mic voice acoustics.",
        music="N/A",
        liveportrait_delta=1.1,
    ),
    "podcast": FormatPreset(
        name="podcast",
        aspect_ratio="16:9",
        width=1280,
        height=720,
        framing="medium close-up seated at a studio desk with broadcast microphone visible at lower frame edge",
        camera_behavior="locked tripod cinema lens with shallow depth of field and zero drift",
        gesture_energy="grounded conversational posture, measured head turns, deliberate hand gestures near chest",
        lighting_mood="warm tungsten studio key light with subtle cool rim separation against dark acoustic panels",
        pacing_note="steady broadcast cadence with natural breath resets between clauses",
        soundscape="Deadened podcast booth ambience with rich proximity-effect vocal presence and faint chair creak.",
        music="N/A",
        liveportrait_delta=0.95,
    ),
    "reporter": FormatPreset(
        name="reporter",
        aspect_ratio="16:9",
        width=1280,
        height=720,
        framing="medium waist-up broadcast stand-up framing positioned slightly off-center",
        camera_behavior="locked news-ENG tripod framing with crisp deep focus on foreground presenter",
        gesture_energy="upright composed posture, minimal torso sway, authoritative chin alignment",
        lighting_mood="balanced neutral daylight key with clean fill and natural outdoor ambient contrast",
        pacing_note="clear, clipped journalistic articulation with crisp sentence endings",
        soundscape="Controlled exterior broadcast mic bed with distant city air and faint wind-screen hush.",
        music="N/A",
        liveportrait_delta=0.85,
    ),
    "car-talk": FormatPreset(
        name="car-talk",
        aspect_ratio="9:16",
        width=768,
        height=1344,
        framing="dashboard-mounted tight head-and-shoulders framing inside a vehicle cabin",
        camera_behavior="gentle road vibration with small amplitude and slow speed while anchored to dashboard",
        gesture_energy="casual driver-seat head glances toward camera, relaxed jaw, subtle shoulder lean",
        lighting_mood="moving dappled daylight through side windows with soft dashboard bounce fill",
        pacing_note="unscripted candid monologue cadence with brief reflective pauses",
        soundscape="Low vehicle cabin road hum, gentle HVAC airflow, and close-cabin voice reflections.",
        music="N/A",
        liveportrait_delta=1.0,
    ),
    "product-demo": FormatPreset(
        name="product-demo",
        aspect_ratio="16:9",
        width=1280,
        height=720,
        framing="clean medium chest-up studio framing with generous negative space for product callouts",
        camera_behavior="slow controlled dolly push-in with small amplitude and slow speed",
        gesture_energy="crisp presenter pointing gestures, upbeat open posture, bright eye engagement",
        lighting_mood="high-key softbox studio lighting with clean rim highlight and neutral backdrop",
        pacing_note="structured, persuasive explainer rhythm highlighting key benefits cleanly",
        soundscape="Clean studio soundstage acoustics with crisp lavalier vocal clarity and faint hand movement.",
        music="Minimal upbeat pizzicato synth pulse at low background level supporting the product walkthrough.",
        liveportrait_delta=1.05,
    ),
    "game-npc": FormatPreset(
        name="game-npc",
        aspect_ratio="16:9",
        width=1280,
        height=720,
        framing="hero dialogue close-up framed slightly below eye line with atmospheric background depth",
        camera_behavior="locked cinematic dialogue camera with slow small-amplitude breath drift",
        gesture_energy="stylized idle breathing loop, purposeful brow shifts, dramatic pause before key lines",
        lighting_mood="dramatic three-point key/rim lighting with environmental bounce matching scene lore",
        pacing_note="theatrical character cadence with weighty beats before and after each line",
        soundscape="Atmospheric world ambience with subtle armor/fabric foley and localized spatial voice reverb.",
        music="Subtle low orchestral drone underscoring the character interaction without masking speech.",
        liveportrait_delta=1.15,
    ),
}


@dataclass(frozen=True)
class EmotionProfile:
    name: str
    vocal_cue: str
    facial_mechanics: str
    wpm_multiplier: float
    tts_speed: float
    lips_expression: float
    expression_multiplier: float


EMOTIONS: dict[str, EmotionProfile] = {
    "neutral": EmotionProfile(
        name="neutral",
        vocal_cue="calm, clear, even conversational tone",
        facial_mechanics="relaxed brows, steady eye contact, natural blink rhythm, composed jaw",
        wpm_multiplier=1.00,
        tts_speed=1.00,
        lips_expression=1.4,
        expression_multiplier=1.00,
    ),
    "excited": EmotionProfile(
        name="excited",
        vocal_cue="bright, energetic, upbeat vocal projection",
        facial_mechanics="lifted outer brows, widened eyes with bright catchlights, animated cheek lift, crisp smile onset",
        wpm_multiplier=1.12,
        tts_speed=1.08,
        lips_expression=1.75,
        expression_multiplier=1.20,
    ),
    "warm": EmotionProfile(
        name="warm",
        vocal_cue="gentle, welcoming, empathetic vocal warmth",
        facial_mechanics="softened lower eyelids, slight genuine cheek raise, relaxed head tilt toward listener",
        wpm_multiplier=0.95,
        tts_speed=0.96,
        lips_expression=1.5,
        expression_multiplier=1.05,
    ),
    "serious": EmotionProfile(
        name="serious",
        vocal_cue="measured, grounded, low-register authority",
        facial_mechanics="steady unblinking gaze, slight brow knit, firm jaw set between phrases, minimal head bob",
        wpm_multiplier=0.90,
        tts_speed=0.94,
        lips_expression=1.35,
        expression_multiplier=0.90,
    ),
    "skeptical": EmotionProfile(
        name="skeptical",
        vocal_cue="dry, questioning inflection with slight hesitation",
        facial_mechanics="one-sided brow raise, subtle chin pullback, narrowed lid aperture, brief sideways glance",
        wpm_multiplier=0.92,
        tts_speed=0.95,
        lips_expression=1.4,
        expression_multiplier=1.05,
    ),
    "urgent": EmotionProfile(
        name="urgent",
        vocal_cue="brisk, intense, pressurized forward momentum",
        facial_mechanics="sharp nasal inhale before speaking, furrowed inner brows, locked forward lean, crisp jaw articulation",
        wpm_multiplier=1.15,
        tts_speed=1.10,
        lips_expression=1.7,
        expression_multiplier=1.15,
    ),
    "whisper": EmotionProfile(
        name="whisper",
        vocal_cue="hushed, close-mic breathy undertone",
        facial_mechanics="slightly parted lips, slow deliberate blinks, minimal head displacement, leaned-in conspiratorial posture",
        wpm_multiplier=0.82,
        tts_speed=0.88,
        lips_expression=1.15,
        expression_multiplier=0.80,
    ),
}


def count_words(text: str) -> int:
    return len(re.findall(r"\S+", text.strip()))


def estimate_speech_duration(
    script_text: str,
    emotion: EmotionProfile,
    beat_padding_sec: float = 1.5,
) -> dict[str, Any]:
    """Estimate spoken runtime at ~150 WPM adjusted by emotion pacing."""
    words = count_words(script_text)
    effective_wpm = BASE_WPM * emotion.wpm_multiplier
    speech_sec = (words / effective_wpm) * 60.0 if words > 0 else 0.0
    total_sec = max(4.0, round(speech_sec + beat_padding_sec, 2))
    return {
        "word_count": words,
        "base_wpm": BASE_WPM,
        "effective_wpm": round(effective_wpm, 1),
        "speech_only_sec": round(speech_sec, 2),
        "beat_padding_sec": beat_padding_sec,
        "estimated_total_sec": total_sec,
    }


def probe_media_duration(media_path: Path) -> float | None:
    """Inspect audio/video duration via ffprobe if available and file exists."""
    if not media_path.is_file():
        return None
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        return None
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        return None
    try:
        val = float(proc.stdout.strip())
        return round(val, 2) if val > 0 else None
    except ValueError:
        return None


def chunk_script_for_h3(script_text: str, max_words_per_clip: int = 32) -> list[str]:
    """Split a long script into MiniMax H3-safe dialogue segments (<= ~32 words / <= 15s)."""
    cleaned = " ".join(script_text.strip().split())
    if not cleaned:
        return []
    if count_words(cleaned) <= max_words_per_clip:
        return [cleaned]

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
    chunks: list[str] = []
    current: list[str] = []
    current_words = 0

    for sent in sentences:
        sw = count_words(sent)
        if sw > max_words_per_clip:
            if current:
                chunks.append(" ".join(current))
                current = []
                current_words = 0
            words = sent.split()
            for idx in range(0, len(words), max_words_per_clip):
                chunks.append(" ".join(words[idx : idx + max_words_per_clip]))
            continue
        if current_words + sw > max_words_per_clip and current:
            chunks.append(" ".join(current))
            current = [sent]
            current_words = sw
        else:
            current.append(sent)
            current_words += sw

    if current:
        chunks.append(" ".join(current))
    return chunks


def build_native_video_manifest(
    *,
    portrait_path: Path,
    audio_path: Path | None,
    script_text: str,
    preset: FormatPreset,
    emotion: EmotionProfile,
    language: str,
    speaker_desc: str,
    aspect_ratio: str,
    duration_override: int | None,
    fps: float,
) -> dict[str, Any]:
    """Build a render_pipeline.py-compatible manifest using i2va + <d> dialogue tags."""
    chunks = chunk_script_for_h3(script_text) if script_text.strip() else [""]
    assets: dict[str, str] = {"portrait_plate": str(portrait_path)}
    if audio_path is not None:
        assets["reference_audio"] = str(audio_path)

    shots: list[dict[str, Any]] = []
    for idx, chunk in enumerate(chunks, start=1):
        shot_id = f"s{idx:02d}"
        wc = count_words(chunk)
        if duration_override is not None and len(chunks) == 1:
            dur = max(4, min(15, int(duration_override)))
        else:
            # Ensure floor(2.5 * (dur - 1.5)) >= wc and 4 <= dur <= 15
            needed = math.ceil((wc / 2.5) + 1.5) if wc > 0 else 5
            dur = max(4, min(15, needed))

        speaker_tag = (
            f"{speaker_desc} (S1), speaking in a {emotion.vocal_cue} voice,"
            if idx == 1
            else "(S1)"
        )
        dialogue_clause = (
            f' {speaker_tag} delivers directly toward camera <d>[{language}] {chunk}</d>.'
            if chunk
            else " remains silently engaged with the camera, breathing steadily with composed expression."
        )

        prompt_parts: list[str] = []
        if idx == 1:
            prompt_parts.append(
                "<Picture 1> matches the exact starting appearance, framing, wardrobe, and environment "
                "at 0.00 seconds into the target video."
            )
            prompt_parts.append("")
        else:
            prompt_parts.append(
                "<Picture 1> anchors the seamless continuation frame from the previous cut "
                "at 0.00 seconds into the target video."
            )
            prompt_parts.append("")

        prompt_parts.extend(
            [
                (
                    f"integrated_multimodal_description: [Shot 1] {preset.framing.capitalize()}, "
                    f"lit with {preset.lighting_mood}. {preset.camera_behavior.capitalize()}. "
                    f"The presenter exhibits {emotion.facial_mechanics} and {preset.gesture_energy}.{dialogue_clause} "
                    f"Keep wardrobe, facial identity, and background environment consistent with <Picture 1>."
                ),
                f"overall_soundscape: {preset.soundscape}",
                f"non_diegetic_music: {preset.music}",
            ]
        )

        shot_obj: dict[str, Any] = {
            "id": shot_id,
            "act": 1,
            "category": "cinematic",
            "mode": "i2va",
            "duration_sec": dur,
            "aspect_ratio": aspect_ratio,
            "prompt": "\n".join(prompt_parts),
        }
        if idx == 1:
            shot_obj["first_frame"] = "portrait_plate"
        else:
            shot_obj["chain_from"] = f"s{idx - 1:02d}"
        if audio_path is not None:
            shot_obj["reference_audios"] = ["reference_audio"]
        shots.append(shot_obj)

    return {
        "project": f"avatar_{preset.name}_{emotion.name}",
        "defaults": {
            "aspect_ratio": aspect_ratio,
            "resolution": "1080p" if max(preset.width, preset.height) >= 1080 else "768p",
            "fps": int(round(fps)),
        },
        "assets": assets,
        "shots": shots,
    }


def patch_comfy_workflow(
    workflow: dict[str, Any],
    *,
    portrait_ref: str,
    audio_ref: str,
    driving_video_ref: str,
    output_prefix: str,
    preset: FormatPreset,
    emotion: EmotionProfile,
    fps: float,
    duration_sec: float,
    seed: int,
) -> dict[str, Any]:
    """Replace placeholder tokens and apply preset/emotion parameters in a ComfyUI workflow."""
    patched = json.loads(json.dumps(workflow))
    replacements = {
        "__PORTRAIT_IMAGE__": portrait_ref,
        "__AUDIO_PATH__": audio_ref,
        "__DRIVING_VIDEO__": driving_video_ref,
        "__OUTPUT_PREFIX__": output_prefix,
    }

    frame_count = max(25, int(round(duration_sec * fps)))

    for node in patched.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        for key, val in list(inputs.items()):
            if isinstance(val, str):
                for token, repl in replacements.items():
                    if token in val:
                        val = val.replace(token, repl)
                inputs[key] = val

        ctype = node.get("class_type", "")
        if ctype == "ImageScale":
            inputs["width"] = preset.width
            inputs["height"] = preset.height
        elif ctype == "RepeatImageBatch":
            inputs["amount"] = frame_count
        elif ctype == "VideoLengthAdjuster":
            inputs["fps"] = float(fps)
        elif ctype == "LatentSyncNode":
            inputs["seed"] = int(seed)
            inputs["lips_expression"] = round(emotion.lips_expression, 2)
        elif ctype == "LivePortraitProcess":
            inputs["delta_multiplier"] = round(preset.liveportrait_delta, 2)
            inputs["expression_multiplier"] = round(emotion.expression_multiplier, 2)
        elif ctype == "VHS_LoadVideo":
            inputs["force_rate"] = int(round(fps))
        elif ctype == "VHS_VideoCombine":
            inputs["frame_rate"] = float(fps)

    return patched


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Open Avatar & Lipsync Studio CLI: portrait + script/audio -> talking presenter video."
    )
    parser.add_argument("--portrait", type=Path, required=True, help="Path to portrait/character image plate")
    parser.add_argument("--script", default="", help="Spoken dialogue script text")
    parser.add_argument("--script-file", type=Path, default=None, help="Path to UTF-8 script text file")
    parser.add_argument("--audio", type=Path, default=None, help="Pre-recorded WAV/MP3 speech audio path")
    parser.add_argument(
        "--format",
        dest="format_preset",
        choices=sorted(FORMAT_PRESETS.keys()),
        default="vlog",
        help="Presenter format preset (default: vlog)",
    )
    parser.add_argument(
        "--emotion",
        choices=sorted(EMOTIONS.keys()),
        default="neutral",
        help="Emotion & delivery profile (default: neutral)",
    )
    parser.add_argument(
        "--backend",
        choices=["native-video", "comfy-latentsync", "comfy-liveportrait"],
        default="native-video",
        help="Execution backend (default: native-video)",
    )
    parser.add_argument(
        "--driving-video",
        type=Path,
        default=None,
        help="Optional driving facial/head-motion video (used by comfy-liveportrait)",
    )
    parser.add_argument("--voice", default=None, help="TTS voice ID when synthesizing audio from --script")
    parser.add_argument("--language", default="English", help="Spoken language label for <d> tags (default: English)")
    parser.add_argument(
        "--speaker-desc",
        default="the on-screen presenter",
        help="Brief visual/vocal speaker description for (S1)",
    )
    parser.add_argument("--aspect-ratio", default=None, help="Override preset aspect ratio (e.g. 16:9, 9:16)")
    parser.add_argument("--duration", type=int, default=None, help="Override target duration in seconds (4..15 for native-video)")
    parser.add_argument("--fps", type=float, default=25.0, help="Target frame rate for ComfyUI workflows (default: 25.0)")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for ComfyUI LatentSync (default: 42)")
    parser.add_argument("--output", "-o", type=Path, default=Path("renders/avatar_out.mp4"), help="Output MP4 path")
    parser.add_argument(
        "--out-manifest",
        type=Path,
        default=None,
        help="Path to write manifest.json when using --backend native-video",
    )
    parser.add_argument("--comfy-url", default=None, help="Override COMFYUI_URL for ComfyUI backends")
    parser.add_argument("--execute", action="store_true", help="Invoke render_pipeline.py immediately for native-video")
    parser.add_argument("--dry-run", action="store_true", help="Print execution plan, WPM estimate, and patched JSON without network/GPU calls")
    return parser


def main(argv: list[str] | None = None) -> int:
    comfy_runner.load_dotenv(Path.cwd())
    args = build_parser().parse_args(argv)

    script_text = (args.script or "").strip()
    if args.script_file:
        if not args.script_file.is_file():
            print(f"[error] Script file not found: {args.script_file}", file=sys.stderr)
            return 2
        script_text = args.script_file.read_text(encoding="utf-8").strip()

    if not script_text and args.audio is None:
        print("[error] Provide --script, --script-file, or --audio.", file=sys.stderr)
        return 2

    if not args.dry_run and not args.portrait.is_file():
        print(f"[error] Portrait image not found: {args.portrait}", file=sys.stderr)
        return 1

    preset = FORMAT_PRESETS[args.format_preset]
    emotion = EMOTIONS[args.emotion]
    aspect_ratio = args.aspect_ratio or preset.aspect_ratio

    wpm_info = estimate_speech_duration(script_text, emotion) if script_text else None
    audio_dur = probe_media_duration(args.audio) if args.audio else None
    resolved_duration = float(
        args.duration
        or audio_dur
        or (wpm_info["estimated_total_sec"] if wpm_info else 6.0)
    )

    plan: dict[str, Any] = {
        "backend": args.backend,
        "format_preset": preset.name,
        "emotion": emotion.name,
        "aspect_ratio": aspect_ratio,
        "portrait": str(args.portrait),
        "audio": str(args.audio) if args.audio else None,
        "driving_video": str(args.driving_video) if args.driving_video else None,
        "estimated_duration_sec": round(resolved_duration, 2),
        "wpm_estimate": wpm_info,
        "audio_probed_duration_sec": audio_dur,
        "preset_profile": {
            "framing": preset.framing,
            "camera_behavior": preset.camera_behavior,
            "gesture_energy": preset.gesture_energy,
            "lighting_mood": preset.lighting_mood,
            "pacing_note": preset.pacing_note,
        },
        "emotion_profile": {
            "vocal_cue": emotion.vocal_cue,
            "facial_mechanics": emotion.facial_mechanics,
            "tts_speed": emotion.tts_speed,
        },
    }

    if args.backend == "native-video":
        manifest = build_native_video_manifest(
            portrait_path=args.portrait,
            audio_path=args.audio,
            script_text=script_text,
            preset=preset,
            emotion=emotion,
            language=args.language,
            speaker_desc=args.speaker_desc,
            aspect_ratio=aspect_ratio,
            duration_override=args.duration,
            fps=args.fps,
        )
        manifest_path = args.out_manifest or args.output.with_suffix(".manifest.json")

        if args.dry_run:
            print(json.dumps({"plan": plan, "manifest_path": str(manifest_path), "manifest": manifest}, indent=2))
            return 0

        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Wrote native-video manifest ({len(manifest['shots'])} shot(s)) -> {manifest_path}")

        if args.execute:
            cmd = [sys.executable, str(SCRIPTS_DIR / "render_pipeline.py"), str(manifest_path)]
            proc = subprocess.run(cmd)
            return proc.returncode
        return 0

    # ComfyUI backends: comfy-latentsync or comfy-liveportrait
    workflow_name = (
        "latentsync_lipsync.json" if args.backend == "comfy-latentsync" else "liveportrait_avatar.json"
    )
    wf_path = WORKFLOWS_DIR / workflow_name
    workflow = comfy_runner.load_workflow(wf_path)

    audio_path = args.audio or args.output.with_suffix(".tts.wav")
    tts_plan: dict[str, Any] | None = None
    if args.audio is None:
        tts_voice = args.voice or os.environ.get("TTS_VOICE", "alloy")
        tts_model = os.environ.get("TTS_MODEL", "tts-1")
        tts_base_url = os.environ.get("TTS_API_BASE_URL", "https://api.example.com/v1")
        tts_api_key = os.environ.get("TTS_API_KEY", "")
        tts_instructions = f"Deliver with {emotion.vocal_cue}; {preset.pacing_note}."
        if args.dry_run:
            tts_plan = {
                "endpoint": generate_tts.resolve_endpoint(tts_base_url),
                "output": str(audio_path),
                "payload": {
                    "model": tts_model,
                    "input": script_text,
                    "voice": tts_voice,
                    "response_format": generate_tts.infer_format(audio_path, None),
                    "speed": emotion.tts_speed,
                    "instructions": tts_instructions,
                },
            }
        else:
            tts_res = generate_tts.generate_one(
                text=script_text,
                out_path=audio_path,
                base_url=tts_base_url,
                api_key=tts_api_key,
                model=tts_model,
                voice=tts_voice,
                speed=emotion.tts_speed,
                response_format=generate_tts.infer_format(audio_path, None),
                instructions=tts_instructions,
                dry_run=False,
                overwrite=False,
            )
            if tts_res.get("duration_sec"):
                resolved_duration = float(tts_res["duration_sec"])
    elif not args.dry_run and not audio_path.is_file():
        print(f"[error] Audio file not found: {audio_path}", file=sys.stderr)
        return 1

    driving_ref = str(args.driving_video) if args.driving_video else "driving_neutral_head.mp4"
    output_prefix = args.output.stem

    patched = patch_comfy_workflow(
        workflow,
        portrait_ref=args.portrait.name if args.dry_run else str(args.portrait),
        audio_ref=audio_path.name if args.dry_run else str(audio_path),
        driving_video_ref=Path(driving_ref).name if args.dry_run else driving_ref,
        output_prefix=output_prefix,
        preset=preset,
        emotion=emotion,
        fps=args.fps,
        duration_sec=resolved_duration,
        seed=args.seed,
    )
    class_types = comfy_runner.validate_workflow_graph(patched)

    if args.dry_run:
        out_obj: dict[str, Any] = {
            "plan": plan,
            "workflow_file": str(wf_path),
            "validated_node_types": class_types,
            "patched_workflow": patched,
        }
        if tts_plan is not None:
            out_obj["tts_synthesis_plan"] = tts_plan
        print(json.dumps(out_obj, indent=2))
        return 0

    if args.backend == "comfy-liveportrait" and not args.driving_video:
        print(
            "[error] comfy-liveportrait requires --driving-video for live ComfyUI execution.",
            file=sys.stderr,
        )
        return 2

    base_url = comfy_runner.resolve_comfy_url(args.comfy_url)
    portrait_up = comfy_runner.http_upload_multipart(base_url, args.portrait.resolve())
    portrait_name = (
        f"{portrait_up['subfolder']}/{portrait_up['name']}"
        if portrait_up.get("subfolder")
        else str(portrait_up.get("name") or args.portrait.name)
    )
    audio_up = comfy_runner.http_upload_multipart(base_url, audio_path.resolve())
    audio_name = (
        f"{audio_up['subfolder']}/{audio_up['name']}"
        if audio_up.get("subfolder")
        else str(audio_up.get("name") or audio_path.name)
    )

    driving_name = driving_ref
    if args.driving_video:
        drv_up = comfy_runner.http_upload_multipart(base_url, args.driving_video.resolve())
        driving_name = (
            f"{drv_up['subfolder']}/{drv_up['name']}"
            if drv_up.get("subfolder")
            else str(drv_up.get("name") or args.driving_video.name)
        )

    live_workflow = patch_comfy_workflow(
        workflow,
        portrait_ref=portrait_name,
        audio_ref=audio_name,
        driving_video_ref=driving_name,
        output_prefix=output_prefix,
        preset=preset,
        emotion=emotion,
        fps=args.fps,
        duration_sec=resolved_duration,
        seed=args.seed,
    )
    comfy_runner.validate_workflow_graph(live_workflow)

    client_id = uuid.uuid4().hex
    prompt_resp = comfy_runner.http_post_json(
        f"{base_url}/prompt",
        {"prompt": live_workflow, "client_id": client_id},
    )
    prompt_id = str(prompt_resp.get("prompt_id") or "")
    if not prompt_id:
        raise RuntimeError(f"ComfyUI /prompt returned no prompt_id: {prompt_resp}")

    outputs = comfy_runner.wait_for_prompt_outputs(
        base_url=base_url,
        prompt_id=prompt_id,
        poll_interval=2.0,
        timeout_sec=1800,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    for idx, rec in enumerate(outputs):
        raw_bytes = comfy_runner.download_view_file(
            base_url=base_url,
            filename=rec["filename"],
            subfolder=rec["subfolder"],
            file_type=rec["type"],
        )
        dest = (
            args.output
            if len(outputs) == 1
            else args.output.with_name(f"{args.output.stem}_{idx + 1:02d}{args.output.suffix}")
        )
        dest.write_bytes(raw_bytes)
        print(f"Saved avatar output ({len(raw_bytes)} bytes) -> {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
