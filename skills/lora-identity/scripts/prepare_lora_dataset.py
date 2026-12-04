#!/usr/bin/env python3
"""Prepare, validate, and normalize an open-weights identity LoRA dataset + ai-toolkit YAML config.

Stdlib-only Python 3.11 + ffmpeg/ffprobe.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

IMAGE_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".bmp",
    ".tif",
    ".tiff",
    ".heic",
    ".avif",
}

MODEL_PRESETS: dict[str, dict[str, object]] = {
    "flux": {
        "name_or_path": "black-forest-labs/FLUX.1-dev",
        "arch": "flux",
        "is_flux": True,
        "default_steps": 1800,
        "default_lr": 1e-4,
        "sample_prompts": [
            "{trigger} {class_word}, tight 85mm close-up portrait, neutral expression, warm tungsten key light",
            "{trigger} {class_word}, medium three-quarter shot walking outdoors in overcast daylight, natural coat",
            "{trigger} {class_word}, full body wide 35mm shot in a rain-slicked alley at dusk, rim lighting",
        ],
    },
    "wan": {
        "name_or_path": "Wan-AI/Wan2.1-T2V-14B-Diffusers",
        "arch": "wan21",
        "is_flux": False,
        "default_steps": 1200,
        "default_lr": 8e-5,
        "sample_prompts": [
            "{trigger} {class_word}, medium close-up turning slowly toward camera, soft indoor window light",
            "{trigger} {class_word}, wide 35mm tracking shot walking across a misty courtyard, overcast daylight",
            "{trigger} {class_word}, head-and-shoulders shot speaking calmly, warm practical lamp lighting",
        ],
    },
    "qwen": {
        "name_or_path": "Qwen/Qwen-Image",
        "arch": "qwen_image",
        "is_flux": False,
        "default_steps": 1500,
        "default_lr": 1e-4,
        "sample_prompts": [
            "{trigger} {class_word}, tight 85mm studio-free portrait, calm expression, natural side light",
            "{trigger} {class_word}, three-quarter waist-up shot in a workshop, wearing canvas workwear",
            "{trigger} {class_word}, full body outdoor shot in cool evening shade, candid stride",
        ],
    },
}

HARDWARE_PROFILES: dict[str, dict[str, object]] = {
    "16gb-vram": {
        "label": "Consumer 16 GB VRAM RTX (FP8/NF4 quantized, CPU offload)",
        "dtype": "bf16",
        "quantize": True,
        "quantize_te": True,
        "low_vram": True,
        "gradient_checkpointing": True,
        "cache_latents_to_disk": True,
        "batch_size": 1,
        "gradient_accumulation_steps": 4,
        "optimizer": "adamw8bit",
        "rank": 16,
        "resolutions": [512, 768, 1024],
        "env_hint": "",
    },
    "dgx-spark-128gb": {
        "label": "NVIDIA DGX Spark GB10 128 GB Unified Memory (native BF16, zero offload)",
        "dtype": "bf16",
        "quantize": False,
        "quantize_te": False,
        "low_vram": False,
        "gradient_checkpointing": False,
        "cache_latents_to_disk": False,
        "batch_size": 4,
        "gradient_accumulation_steps": 1,
        "optimizer": "adamw",
        "rank": 32,
        "resolutions": [768, 1024, 1280],
        "env_hint": "",
    },
    "strix-halo-128gb": {
        "label": "AMD Strix Halo 128 GB Unified Memory / ROCm (native BF16, zero offload)",
        "dtype": "bf16",
        "quantize": False,
        "quantize_te": False,
        "low_vram": False,
        "gradient_checkpointing": True,
        "cache_latents_to_disk": False,
        "batch_size": 2,
        "gradient_accumulation_steps": 2,
        "optimizer": "adamw",
        "rank": 32,
        "resolutions": [768, 1024],
        "env_hint": "PYTORCH_HIP_ALLOC_CONF=expandable_segments:True",
    },
}


@dataclass
class CandidateImage:
    source: Path
    width: int
    height: int
    codec: str
    pix_fmt: str
    warnings: list[str]


def require_binary(name: str) -> str:
    """Locate an executable on PATH or raise a clear error."""
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f"Required binary '{name}' not found on PATH. Install ffmpeg/ffprobe.")
    return found


def validate_trigger(trigger: str) -> str:
    """Validate trigger token contains safe characters and no whitespace."""
    cleaned = trigger.strip()
    if not cleaned or not re.fullmatch(r"[A-Za-z0-9_-]{2,48}", cleaned):
        raise ValueError(
            f"Invalid --trigger '{trigger}'. Use 2-48 alphanumeric/underscore/hyphen characters with no spaces."
        )
    return cleaned


def probe_image(path: Path, ffprobe_bin: str) -> tuple[int, int, str, str]:
    """Inspect an image via ffprobe and return (width, height, codec_name, pix_fmt)."""
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=width,height,codec_name,pix_fmt",
        "-of",
        "json",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or f"ffprobe failed with exit {res.returncode}")

    try:
        payload = json.loads(res.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid ffprobe JSON output: {exc}") from exc

    streams = payload.get("streams") or []
    if not streams:
        raise RuntimeError("No readable video/image stream found")

    stream = streams[0]
    width = int(stream.get("width") or 0)
    height = int(stream.get("height") or 0)
    codec = str(stream.get("codec_name") or "unknown")
    pix_fmt = str(stream.get("pix_fmt") or "unknown")
    if width <= 0 or height <= 0:
        raise RuntimeError(f"Invalid dimensions {width}x{height}")
    return width, height, codec, pix_fmt


def scan_candidates(
    input_dir: Path,
    ffprobe_bin: str,
    min_dim: int,
    min_aspect: float,
    max_aspect: float,
) -> tuple[list[CandidateImage], list[tuple[Path, str]]]:
    """Validate all candidate image files in input_dir."""
    if not input_dir.is_dir():
        raise FileNotFoundError(f"Input directory does not exist: {input_dir}")

    files = sorted(
        p for p in input_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )
    accepted: list[CandidateImage] = []
    rejected: list[tuple[Path, str]] = []

    for path in files:
        try:
            w, h, codec, pix_fmt = probe_image(path, ffprobe_bin)
        except Exception as exc:
            rejected.append((path, f"unreadable ({exc})"))
            continue

        short_edge = min(w, h)
        aspect = w / h
        if short_edge < min_dim:
            rejected.append((path, f"resolution {w}x{h} below --min-dim {min_dim}px"))
            continue
        if aspect < min_aspect or aspect > max_aspect:
            rejected.append(
                (path, f"aspect ratio {aspect:.2f} outside [{min_aspect:.2f}, {max_aspect:.2f}]")
            )
            continue

        warnings: list[str] = []
        if short_edge < 768:
            warnings.append(f"short edge {short_edge}px < 768px ideal minimum")
        accepted.append(
            CandidateImage(
                source=path,
                width=w,
                height=h,
                codec=codec,
                pix_fmt=pix_fmt,
                warnings=warnings,
            )
        )

    return accepted, rejected


def build_scale_filter(max_edge: int) -> str:
    """Construct an ffmpeg scale filter keeping even dimensions and optional max_edge clamp."""
    if max_edge > 0:
        return (
            f"scale='if(gt(max(iw,ih),{max_edge}),"
            f"if(gte(iw,ih),{max_edge},-2),"
            f"trunc(iw/2)*2)':'if(gt(max(iw,ih),{max_edge}),"
            f"if(gte(iw,ih),-2,{max_edge}),"
            f"trunc(ih/2)*2)'"
        )
    return "scale=trunc(iw/2)*2:trunc(ih/2)*2"


def normalize_image(
    ffmpeg_bin: str,
    src_path: Path,
    dst_path: Path,
    out_format: str,
    max_edge: int,
) -> None:
    """Strip all metadata and write a clean baseline JPEG or RGB PNG via ffmpeg."""
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    vf = build_scale_filter(max_edge)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(src_path),
        "-map_metadata",
        "-1",
        "-vf",
        vf,
    ]
    if out_format == "jpg":
        cmd.extend(["-c:v", "mjpeg", "-q:v", "2", "-pix_fmt", "yuvj420p"])
    else:
        cmd.extend(["-c:v", "png", "-pix_fmt", "rgb24"])
    cmd.append(str(dst_path))

    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed for {src_path.name}: {res.stderr.strip()}")

    if out_format == "jpg":
        header = dst_path.read_bytes()[:4096]
        if b"\xff\xc0" not in header:
            print(
                f"[warn] SOF0 baseline marker missing in first 4KB of {dst_path.name}",
                file=sys.stderr,
            )


def build_caption_template(trigger: str, class_word: str, source_stem: str) -> str:
    """Create a starter caption prompting the author to fill variable scene cues only."""
    cleaned_hint = re.sub(r"[_\-]+", " ", source_stem).strip()
    return (
        f"{trigger} {class_word}, "
        f"[FRAMING: headshot / head-and-shoulders / three-quarter / full body], "
        f"[EXPRESSION & GAZE: neutral / smiling / looking off-camera], "
        f"[WARDROBE: describe outfit], "
        f"[SETTING & LIGHTING: describe background and light source] "
        f"# source={cleaned_hint}"
    )


def yaml_quote(value: str) -> str:
    """Quote a string safely for YAML without third-party libraries."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def render_ai_toolkit_yaml(
    *,
    job_name: str,
    dataset_dir: Path,
    training_dir: Path,
    trigger: str,
    class_word: str,
    profile_name: str,
    model_name: str,
    steps_override: int | None,
    rank_override: int | None,
) -> str:
    """Emit a self-contained ai-toolkit YAML training config using stdlib formatting."""
    prof = HARDWARE_PROFILES[profile_name]
    mod = MODEL_PRESETS[model_name]

    steps = steps_override if steps_override is not None else int(mod["default_steps"])  # type: ignore[arg-type]
    rank = rank_override if rank_override is not None else int(prof["rank"])  # type: ignore[arg-type]
    lr = float(mod["default_lr"])  # type: ignore[arg-type]
    resolutions = prof["resolutions"]
    sample_prompts: list[str] = [
        p.format(trigger=trigger, class_word=class_word)
        for p in mod["sample_prompts"]  # type: ignore[attr-defined]
    ]

    dataset_posix = dataset_dir.as_posix()
    training_posix = training_dir.as_posix()

    lines = [
        f"# ai-toolkit LoRA configuration generated by prepare_lora_dataset.py",
        f"# Profile: {profile_name} ({prof['label']})",
        f"# Model:   {model_name} ({mod['name_or_path']})",
    ]
    if prof["env_hint"]:
        lines.append(f"# Recommended env: export {prof['env_hint']}")

    lines.extend(
        [
            "---",
            "job: extension",
            "config:",
            f"  name: {yaml_quote(job_name)}",
            "  process:",
            "    - type: sd_trainer",
            f"      training_folder: {yaml_quote(training_posix)}",
            "      device: cuda:0",
            f"      trigger_word: {yaml_quote(trigger)}",
            "      network:",
            "        type: lora",
            f"        linear: {rank}",
            f"        linear_alpha: {rank}",
            "      save:",
            f"        dtype: {prof['dtype']}",
            "        save_every: 250",
            "        max_step_saves_to_keep: 6",
            "        push_to_hub: false",
            "      datasets:",
            f"        - folder_path: {yaml_quote(dataset_posix)}",
            "          caption_ext: txt",
            "          caption_dropout_rate: 0.05",
            "          shuffle_tokens: false",
            f"          cache_latents_to_disk: {'true' if prof['cache_latents_to_disk'] else 'false'}",
            "          resolution:",
        ]
    )
    for res_val in resolutions:  # type: ignore[attr-defined]
        lines.append(f"            - {res_val}")

    lines.extend(
        [
            "      train:",
            f"        batch_size: {prof['batch_size']}",
            f"        steps: {steps}",
            f"        gradient_accumulation_steps: {prof['gradient_accumulation_steps']}",
            "        train_unet: true",
            "        train_text_encoder: false",
            f"        gradient_checkpointing: {'true' if prof['gradient_checkpointing'] else 'false'}",
            "        noise_scheduler: flowmatch",
            f"        optimizer: {prof['optimizer']}",
            f"        lr: {lr:.1e}",
            "        ema_config:",
            "          use_ema: true",
            "          ema_decay: 0.99",
            f"        dtype: {prof['dtype']}",
            "      model:",
            f"        name_or_path: {yaml_quote(str(mod['name_or_path']))}",
            f"        arch: {yaml_quote(str(mod['arch']))}",
            f"        is_flux: {'true' if mod['is_flux'] else 'false'}",
            f"        quantize: {'true' if prof['quantize'] else 'false'}",
            f"        quantize_te: {'true' if prof['quantize_te'] else 'false'}",
            f"        low_vram: {'true' if prof['low_vram'] else 'false'}",
            "      sample:",
            "        sampler: flowmatch",
            "        sample_every: 250",
            "        width: 1024",
            "        height: 1024",
            "        prompts:",
        ]
    )
    for sp in sample_prompts:
        lines.append(f"          - {yaml_quote(sp)}")
    lines.extend(
        [
            "        neg: \"\"",
            "        seed: 42",
            "        walk_seed: true",
            "        guidance_scale: 3.5",
            "        sample_steps: 20",
            "meta:",
            f"  name: {yaml_quote(job_name)}",
            "  version: \"1.0\"",
            "",
        ]
    )
    return "\n".join(lines)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate, strip metadata, caption, and emit an ai-toolkit YAML config for identity LoRAs."
    )
    parser.add_argument("--input-dir", required=True, help="Directory of raw candidate photos.")
    parser.add_argument(
        "--output-dir",
        required=True,
        help="Destination directory for dataset/, .txt captions, and train_config.yaml.",
    )
    parser.add_argument(
        "--trigger",
        required=True,
        help="Rare trigger token for the identity (e.g. k7m_elena).",
    )
    parser.add_argument(
        "--class-word",
        default="person",
        help="Broad class noun paired with trigger (e.g. person, character). Default: person.",
    )
    parser.add_argument(
        "--profile",
        required=True,
        choices=sorted(HARDWARE_PROFILES.keys()),
        help="Target hardware profile for ai-toolkit config.",
    )
    parser.add_argument(
        "--model",
        default="flux",
        choices=sorted(MODEL_PRESETS.keys()),
        help="Base model family for ai-toolkit config. Default: flux.",
    )
    parser.add_argument(
        "--format",
        default="jpg",
        choices=["jpg", "png"],
        help="Normalized dataset image format. Default: jpg.",
    )
    parser.add_argument(
        "--min-dim",
        type=int,
        default=512,
        help="Minimum short-edge pixel dimension to accept. Default: 512.",
    )
    parser.add_argument(
        "--max-edge",
        type=int,
        default=0,
        help="Optional max long-edge clamp in pixels (0 keeps original even size). Default: 0.",
    )
    parser.add_argument(
        "--min-aspect",
        type=float,
        default=0.40,
        help="Minimum accepted width/height aspect ratio. Default: 0.40.",
    )
    parser.add_argument(
        "--max-aspect",
        type=float,
        default=2.50,
        help="Maximum accepted width/height aspect ratio. Default: 2.50.",
    )
    parser.add_argument("--steps", type=int, default=None, help="Override training step count.")
    parser.add_argument("--rank", type=int, default=None, help="Override LoRA rank.")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing output files.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate photos via ffprobe and print planned actions + YAML config without writing files.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        trigger = validate_trigger(args.trigger)
        ffprobe_bin = require_binary("ffprobe")
        ffmpeg_bin = require_binary("ffmpeg") if not args.dry_run else shutil.which("ffmpeg")
    except Exception as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2

    input_dir = Path(args.input_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    dataset_dir = output_dir / "dataset"
    training_dir = output_dir / "output"
    yaml_path = output_dir / "train_config.yaml"

    try:
        accepted, rejected = scan_candidates(
            input_dir=input_dir,
            ffprobe_bin=ffprobe_bin,
            min_dim=args.min_dim,
            min_aspect=args.min_aspect,
            max_aspect=args.max_aspect,
        )
    except Exception as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2

    print(f"Scanned {input_dir}: {len(accepted)} accepted, {len(rejected)} rejected")
    for path, reason in rejected:
        print(f"  [reject] {path.name}: {reason}")
    for item in accepted:
        warn_str = f" | WARN: {'; '.join(item.warnings)}" if item.warnings else ""
        print(f"  [accept] {item.source.name}: {item.width}x{item.height} ({item.codec}/{item.pix_fmt}){warn_str}")

    if not accepted:
        print("[error] No valid candidate images passed validation.", file=sys.stderr)
        return 1

    if len(accepted) < 15:
        print(
            f"[warn] Only {len(accepted)} valid photos found; 15-25 diverse photos are recommended.",
            file=sys.stderr,
        )
    elif len(accepted) > 25:
        print(
            f"[warn] {len(accepted)} photos found; consider pruning redundant shots to 15-25.",
            file=sys.stderr,
        )

    job_name = f"{trigger}_{args.model}_{args.profile}".replace("-", "_")
    yaml_text = render_ai_toolkit_yaml(
        job_name=job_name,
        dataset_dir=dataset_dir,
        training_dir=training_dir,
        trigger=trigger,
        class_word=args.class_word.strip(),
        profile_name=args.profile,
        model_name=args.model,
        steps_override=args.steps,
        rank_override=args.rank,
    )

    if args.dry_run:
        print("\n[dry-run] Planned normalized files:")
        for idx, item in enumerate(accepted, start=1):
            stem = f"{idx:03d}_{item.source.stem}"
            print(f"  {dataset_dir / (stem + '.' + args.format)} + {stem}.txt")
        print(f"\n[dry-run] Planned config: {yaml_path}")
        print("--- BEGIN ai-toolkit YAML ---")
        print(yaml_text)
        print("--- END ai-toolkit YAML ---")
        return 0

    assert ffmpeg_bin is not None
    dataset_dir.mkdir(parents=True, exist_ok=True)
    training_dir.mkdir(parents=True, exist_ok=True)

    for idx, item in enumerate(accepted, start=1):
        stem = f"{idx:03d}_{item.source.stem}"
        img_out = dataset_dir / f"{stem}.{args.format}"
        txt_out = dataset_dir / f"{stem}.txt"

        if img_out.exists() and not args.overwrite:
            print(f"[skip] {img_out.name} exists (pass --overwrite to regenerate)")
        else:
            normalize_image(
                ffmpeg_bin=ffmpeg_bin,
                src_path=item.source,
                dst_path=img_out,
                out_format=args.format,
                max_edge=args.max_edge,
            )

        if txt_out.exists() and not args.overwrite:
            print(f"[skip] {txt_out.name} exists (preserving manual edits)")
        else:
            caption = build_caption_template(trigger, args.class_word.strip(), item.source.stem)
            txt_out.write_text(caption + "\n", encoding="utf-8")

    if yaml_path.exists() and not args.overwrite:
        print(f"[skip] {yaml_path} exists (pass --overwrite to replace)")
    else:
        yaml_path.write_text(yaml_text, encoding="utf-8")

    print(f"\nDataset ready: {dataset_dir} ({len(accepted)} pairs)")
    print(f"Config ready:  {yaml_path}")
    print("Next step: replace the bracketed [PLACEHOLDERS] in each .txt caption, then run:")
    print(f"  python run.py {yaml_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
