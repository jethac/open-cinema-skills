#!/usr/bin/env python3
"""Unified Local MCP Server for open-cinema-skills (Python 3.11+ stdlib only).

Exposes local cinema production, validation, rendering, QC, storyboard, NLE
export, Editing Room, avatar lipsync, motion transfer, motion graphics, DaVinci
Resolve bridge, and ComfyUI preflight tools plus all installed skills/*/SKILL.md
resources over standard Model Context Protocol (JSON-RPC 2.0):

  - Protocol versions: 2024-11-05, 2025-03-26
  - Transports:
      * --transport stdio (default, newline-delimited JSON-RPC, logs to stderr)
      * --transport http --host 127.0.0.1 --port 8770 (Streamable HTTP POST /mcp + GET /health)
  - Inspection: --list-tools
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import shlex
import signal
import subprocess
import sys
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS_DIR.parent
SKILLS_DIR = REPO_ROOT / "skills"

SUPPORTED_PROTOCOLS = ("2025-03-26", "2024-11-05")
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8770
MAX_HTTP_BODY_BYTES = 16 * 1024 * 1024

LOG = logging.getLogger("open_cinema_mcp")


def load_server_meta() -> tuple[str, str]:
    plugin_path = REPO_ROOT / "plugin.json"
    if plugin_path.is_file():
        try:
            data = json.loads(plugin_path.read_text(encoding="utf-8"))
            name = str(data.get("name") or "open-cinema-skills")
            version = str(data.get("version") or "0.6.0")
            return name, version
        except Exception:
            pass
    return "open-cinema-skills", "0.6.0"


SERVER_NAME, SERVER_VERSION = load_server_meta()


def _parse_frontmatter_description(markdown_text: str) -> str:
    """Extract concise description from SKILL.md YAML frontmatter without external deps."""
    lines = markdown_text.splitlines()
    if not lines or lines[0].strip() != "---":
        for line in lines:
            stripped = line.strip().lstrip("#").strip()
            if stripped:
                return stripped[:240]
        return ""

    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return ""

    fm_lines = lines[1:end_idx]
    for i, line in enumerate(fm_lines):
        m = re.match(r"^description\s*:\s*(.*)$", line)
        if not m:
            continue
        val = m.group(1).strip()
        if val in ("|", ">", "|-", ">-"):
            collected: list[str] = []
            for j in range(i + 1, len(fm_lines)):
                sub = fm_lines[j]
                if sub and not sub[0].isspace():
                    break
                collected.append(sub.strip())
            return " ".join(part for part in collected if part)[:300]
        return val.strip("\"'")[:300]
    return ""


def discover_skill_resources() -> list[dict[str, Any]]:
    """Return sorted list of skill://<repo>/<skill-name> resources."""
    resources: list[dict[str, Any]] = []
    if not SKILLS_DIR.is_dir():
        return resources
    for skill_dir in sorted(SKILLS_DIR.iterdir(), key=lambda p: p.name):
        if not skill_dir.is_dir():
            continue
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.is_file():
            continue
        text = skill_md.read_text(encoding="utf-8", errors="replace")
        desc = _parse_frontmatter_description(text) or f"{skill_dir.name} skill documentation"
        resources.append(
            {
                "uri": f"skill://{SERVER_NAME}/{skill_dir.name}",
                "name": skill_dir.name,
                "title": f"{SERVER_NAME}: {skill_dir.name}",
                "description": desc,
                "mimeType": "text/markdown",
                "_path": str(skill_md),
            }
        )
    return resources


def _coerce_args_list(raw_args: Any) -> list[str]:
    """Convert raw CLI args (list[str] or shell-quoted string) into argv tokens."""
    if raw_args is None:
        return []
    if isinstance(raw_args, list):
        return [str(x) for x in raw_args if str(x) != ""]
    if isinstance(raw_args, str):
        return shlex.split(raw_args) if raw_args.strip() else []
    raise ValueError("args must be an array of CLI strings, an option object, or a CLI string")


def _dict_to_cli_flags(
    mapping: dict[str, Any],
    positional_keys: tuple[str, ...] = (),
    repeatable_keys: tuple[str, ...] = (),
    bool_flag_map: dict[str, str] | None = None,
) -> list[str]:
    """Convert a structured JSON dict into CLI positional args + --kebab-case flags."""
    argv: list[str] = []
    bool_flag_map = bool_flag_map or {}
    handled: set[str] = set()

    for pkey in positional_keys:
        if pkey in mapping and mapping[pkey] is not None:
            argv.append(str(mapping[pkey]))
            handled.add(pkey)

    for key, val in mapping.items():
        if key in handled or val is None:
            continue
        if key in bool_flag_map:
            if bool(val):
                argv.append(bool_flag_map[key])
            continue
        flag = "--" + key.replace("_", "-")
        if isinstance(val, bool):
            if val:
                argv.append(flag)
        elif key in repeatable_keys and isinstance(val, list):
            for item in val:
                argv.extend([flag, str(item)])
        elif isinstance(val, list):
            argv.extend([flag, ",".join(str(x) for x in val)])
        elif isinstance(val, dict):
            argv.extend([flag, json.dumps(val)])
        else:
            argv.extend([flag, str(val)])
    return argv


def _run_script(
    script_rel: str,
    args: list[str],
    *,
    timeout: int = 300,
    parse_json_stdout: bool = False,
) -> tuple[bool, dict[str, Any]]:
    """Run a Python script in this repository and capture structured output."""
    script_path = (REPO_ROOT / script_rel).resolve()
    if not script_path.is_file():
        return True, {
            "ok": False,
            "error": f"Script not found: {script_rel}",
        }

    cmd = [sys.executable, str(script_path), *args]
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"

    LOG.info("Executing: %s", " ".join(cmd))
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return True, {
            "ok": False,
            "error": f"Command timed out after {timeout}s",
            "command": cmd,
        }
    except OSError as exc:
        return True, {
            "ok": False,
            "error": f"Failed to execute script: {exc}",
            "command": cmd,
        }

    stdout = proc.stdout.strip()
    stderr = proc.stderr.strip()
    parsed: Any = stdout
    if parse_json_stdout and stdout:
        try:
            parsed = json.loads(stdout)
        except json.JSONDecodeError:
            parsed = stdout

    payload: dict[str, Any] = {
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "command": [Path(sys.executable).name, script_rel, *args],
        "output": parsed,
    }
    if stderr:
        payload["stderr"] = stderr

    return proc.returncode != 0, payload


def _tool_result(payload: dict[str, Any], is_error: bool) -> dict[str, Any]:
    return {
        "content": [
            {
                "type": "text",
                "text": json.dumps(payload, indent=2, ensure_ascii=False),
            }
        ],
        "isError": is_error,
    }


def _handle_validate_manifest(args: dict[str, Any]) -> dict[str, Any]:
    manifest_path = args.get("manifest_path")
    if not manifest_path:
        return _tool_result({"ok": False, "error": "manifest_path is required"}, True)
    manifest_file = Path(str(manifest_path))
    if not manifest_file.is_file():
        return _tool_result({"ok": False, "error": f"Manifest file not found: {manifest_path}"}, True)

    cli_args = [str(manifest_file), "--json"]
    if args.get("skip_files"):
        cli_args.append("--skip-files")

    is_err, payload = _run_script("scripts/validate_manifest.py", cli_args, timeout=60, parse_json_stdout=True)
    # validate_manifest.py exits 1 when the manifest itself has schema/asset errors,
    # even though the validation tool succeeded in producing a JSON report.
    if isinstance(payload.get("output"), dict):
        payload["valid"] = payload["exit_code"] == 0
        payload["ok"] = True
        return _tool_result(payload, False)
    return _tool_result(payload, is_err)


def _handle_render_pipeline(args: dict[str, Any]) -> dict[str, Any]:
    manifest_path = args.get("manifest_path")
    if not manifest_path:
        return _tool_result({"ok": False, "error": "manifest_path is required"}, True)
    dry_run = True if "dry_run" not in args else bool(args.get("dry_run"))

    cli_args = [str(manifest_path)]
    if dry_run:
        cli_args.append("--dry-run")
    shots = args.get("shots")
    if shots:
        shots_str = ",".join(str(s) for s in shots) if isinstance(shots, list) else str(shots)
        cli_args.extend(["--shots", shots_str])
    if args.get("concurrency") is not None:
        cli_args.extend(["--concurrency", str(int(args["concurrency"]))])
    if args.get("model"):
        cli_args.extend(["--model", str(args["model"])])
    if args.get("force"):
        cli_args.append("--force")
    if args.get("schema"):
        cli_args.extend(["--schema", str(args["schema"])])

    is_err, payload = _run_script(
        "scripts/render_pipeline.py",
        cli_args,
        timeout=120 if dry_run else 1800,
    )
    return _tool_result(payload, is_err)


def _handle_qc_clips(args: dict[str, Any]) -> dict[str, Any]:
    manifest_path = args.get("manifest_path")
    if not manifest_path:
        return _tool_result({"ok": False, "error": "manifest_path is required"}, True)

    cli_args = [str(manifest_path)]
    if args.get("clips_dir"):
        cli_args.extend(["--clips-dir", str(args["clips_dir"])])
    if args.get("out_dir"):
        cli_args.extend(["--out-dir", str(args["out_dir"])])
    if "strips" in args and args["strips"] is not None:
        cli_args.append("--strips" if bool(args["strips"]) else "--no-strips")

    is_err, payload = _run_script("scripts/qc_clips.py", cli_args, timeout=300)
    return _tool_result(payload, is_err)


def _handle_build_storyboard(args: dict[str, Any]) -> dict[str, Any]:
    manifest_path = args.get("manifest_path")
    output_path = args.get("output_path")
    if not manifest_path:
        return _tool_result({"ok": False, "error": "manifest_path is required"}, True)
    if not output_path:
        output_path = str(Path(str(manifest_path)).resolve().parent / "storyboard.html")

    cli_args = ["--manifest", str(manifest_path), "--output", str(output_path)]
    if args.get("embed_images"):
        cli_args.append("--embed-images")
    if args.get("columns") is not None:
        cli_args.extend(["--columns", str(args["columns"])])
    if args.get("title"):
        cli_args.extend(["--title", str(args["title"])])

    is_err, payload = _run_script("scripts/build_storyboard.py", cli_args, timeout=120)
    payload["output_path"] = str(output_path)
    return _tool_result(payload, is_err)


def _handle_export_timeline(args: dict[str, Any]) -> dict[str, Any]:
    manifest_path = args.get("manifest_path")
    if not manifest_path:
        return _tool_result({"ok": False, "error": "manifest_path is required"}, True)

    fmt = str(args.get("format") or "otio").lower()
    if fmt not in ("otio", "kdenlive", "fcpxml", "fcp7xml"):
        return _tool_result(
            {"ok": False, "error": f"Unsupported format '{fmt}'. Expected otio|kdenlive|fcpxml|fcp7xml"},
            True,
        )

    ext_map = {"otio": ".otio", "kdenlive": ".kdenlive", "fcpxml": ".fcpxml", "fcp7xml": ".xml"}
    output_path = args.get("output_path")
    if not output_path:
        m_path = Path(str(manifest_path)).resolve()
        output_path = str(m_path.with_suffix(ext_map[fmt]))

    if fmt == "kdenlive":
        cli_args = ["--manifest", str(manifest_path), "--output", str(output_path)]
        if args.get("absolute_paths"):
            cli_args.append("--absolute-paths")
        if args.get("no_missing_error") is False:
            cli_args.append("--strict")
        is_err, payload = _run_script("scripts/kdenlive_bridge.py", cli_args, timeout=120)
    else:
        cli_args = [str(manifest_path), "--output", str(output_path), "--format", fmt]
        if args.get("absolute_paths"):
            cli_args.append("--absolute-paths")
        if args.get("no_missing_error"):
            cli_args.append("--no-missing-error")
        is_err, payload = _run_script("scripts/export_otio.py", cli_args, timeout=120)

    payload["format"] = fmt
    payload["output_path"] = str(output_path)
    return _tool_result(payload, is_err)


def _handle_editing_room_action(args: dict[str, Any]) -> dict[str, Any]:
    action = str(args.get("action") or "")
    valid_actions = ("split", "add-layer", "render", "reassemble")
    if action not in valid_actions:
        return _tool_result({"ok": False, "error": f"action must be one of {valid_actions}"}, True)

    dry_run = True if "dry_run" not in args else bool(args.get("dry_run"))
    raw_args = args.get("args")

    if isinstance(raw_args, dict):
        pos_map = {
            "split": ("input_video",),
            "add-layer": ("session_file",),
            "render": ("session_file",),
            "reassemble": ("session_file",),
        }
        sub_args = _dict_to_cli_flags(raw_args, positional_keys=pos_map[action])
    else:
        sub_args = _coerce_args_list(raw_args)

    # Only editing_room.py render accepts --dry-run. For mutating subcommands
    # (split/add-layer/reassemble), return the exact dry-run plan without disk mutation.
    if dry_run and action != "render":
        return _tool_result(
            {
                "ok": True,
                "dry_run": True,
                "action": action,
                "command": [Path(sys.executable).name, "scripts/editing_room.py", action, *sub_args],
                "note": f"Dry-run preview: pass dry_run=false to execute editing_room.py {action}.",
            },
            False,
        )

    cli_args = [action, *sub_args]
    if dry_run and action == "render" and "--dry-run" not in cli_args:
        cli_args.append("--dry-run")

    is_err, payload = _run_script(
        "scripts/editing_room.py",
        cli_args,
        timeout=120 if dry_run else 1800,
    )
    return _tool_result(payload, is_err)


def _handle_lipsync_pipeline(args: dict[str, Any]) -> dict[str, Any]:
    portrait = args.get("portrait")
    if not portrait:
        return _tool_result({"ok": False, "error": "portrait is required"}, True)
    dry_run = True if "dry_run" not in args else bool(args.get("dry_run"))
    backend = str(args.get("backend") or "native-video")

    cli_args = ["--portrait", str(portrait), "--backend", backend]
    if args.get("script"):
        cli_args.extend(["--script", str(args["script"])])
    if args.get("audio"):
        cli_args.extend(["--audio", str(args["audio"])])
    if args.get("format"):
        cli_args.extend(["--format", str(args["format"])])
    if args.get("emotion"):
        cli_args.extend(["--emotion", str(args["emotion"])])
    if args.get("output"):
        cli_args.extend(["--output", str(args["output"])])
    if args.get("voice"):
        cli_args.extend(["--voice", str(args["voice"])])
    if args.get("duration") is not None:
        cli_args.extend(["--duration", str(int(args["duration"]))])
    if args.get("aspect_ratio"):
        cli_args.extend(["--aspect-ratio", str(args["aspect_ratio"])])
    if args.get("driving_video"):
        cli_args.extend(["--driving-video", str(args["driving_video"])])

    if dry_run:
        cli_args.append("--dry-run")
    elif backend == "native-video":
        cli_args.append("--execute")

    is_err, payload = _run_script(
        "scripts/lipsync_pipeline.py",
        cli_args,
        timeout=120 if dry_run else 1800,
    )
    return _tool_result(payload, is_err)


def _handle_motion_transfer(args: dict[str, Any]) -> dict[str, Any]:
    subcommand = str(args.get("subcommand") or "")
    if subcommand not in ("drive", "recast"):
        return _tool_result({"ok": False, "error": "subcommand must be 'drive' or 'recast'"}, True)
    dry_run = True if "dry_run" not in args else bool(args.get("dry_run"))
    raw_args = args.get("args")

    if isinstance(raw_args, dict):
        sub_args = _dict_to_cli_flags(raw_args)
    else:
        sub_args = _coerce_args_list(raw_args)

    cli_args = [subcommand, *sub_args]
    if dry_run and "--dry-run" not in cli_args:
        cli_args.append("--dry-run")

    is_err, payload = _run_script(
        "scripts/motion_transfer.py",
        cli_args,
        timeout=120 if dry_run else 1800,
    )
    return _tool_result(payload, is_err)


def _handle_render_motion_gfx(args: dict[str, Any]) -> dict[str, Any]:
    template = str(args.get("template") or "")
    valid_templates = ("kinetic-title", "lower-third", "callout-hud")
    if template not in valid_templates:
        return _tool_result(
            {"ok": False, "error": f"template must be one of {valid_templates}"},
            True,
        )
    dry_run = True if "dry_run" not in args else bool(args.get("dry_run"))
    raw_args = args.get("args")

    if isinstance(raw_args, dict):
        sub_args = _dict_to_cli_flags(raw_args)
    else:
        sub_args = _coerce_args_list(raw_args)

    cli_args = [template, *sub_args]
    if dry_run and "--dry-run" not in cli_args:
        cli_args.append("--dry-run")

    is_err, payload = _run_script("scripts/render_motion_gfx.py", cli_args, timeout=300)
    return _tool_result(payload, is_err)


def _handle_resolve_bridge(args: dict[str, Any]) -> dict[str, Any]:
    subcommand = str(args.get("subcommand") or "")
    valid_subs = ("status", "generate-at-playhead", "import-otio", "sync-markers")
    if subcommand not in valid_subs:
        return _tool_result({"ok": False, "error": f"subcommand must be one of {valid_subs}"}, True)

    mock = bool(args.get("mock", False))
    dry_run = True if "dry_run" not in args else bool(args.get("dry_run"))
    raw_args = args.get("args")

    if isinstance(raw_args, dict):
        sub_args = _dict_to_cli_flags(raw_args, repeatable_keys=("image", "video", "audio"))
    else:
        sub_args = _coerce_args_list(raw_args)

    cli_args = [subcommand, *sub_args]
    if mock and "--mock" not in cli_args:
        cli_args.append("--mock")

    if subcommand == "generate-at-playhead":
        if dry_run and "--dry-run" not in cli_args:
            cli_args.append("--dry-run")
    elif dry_run and subcommand == "import-otio" and not mock:
        return _tool_result(
            {
                "ok": True,
                "dry_run": True,
                "subcommand": subcommand,
                "command": [Path(sys.executable).name, "scripts/resolve_bridge.py", *cli_args],
                "note": "Dry-run preview: pass dry_run=false (or mock=true) to execute import-otio.",
            },
            False,
        )

    is_err, payload = _run_script(
        "scripts/resolve_bridge.py",
        cli_args,
        timeout=120,
        parse_json_stdout=True,
    )
    return _tool_result(payload, is_err)


def _handle_comfy_preflight(args: dict[str, Any]) -> dict[str, Any]:
    cli_args = ["--preflight"]
    if args.get("comfy_url"):
        cli_args.extend(["--url", str(args["comfy_url"])])
    if args.get("nodes"):
        nodes = args["nodes"]
        nodes_str = ",".join(str(n) for n in nodes) if isinstance(nodes, list) else str(nodes)
        cli_args.extend(["--nodes", nodes_str])
    if args.get("workflow"):
        cli_args.extend(["--workflow", str(args["workflow"])])

    is_err, payload = _run_script("scripts/comfy_runner.py", cli_args, timeout=30, parse_json_stdout=True)
    return _tool_result(payload, is_err)


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "validate_manifest",
        "description": "Validate an open-cinema-skills manifest.json against shot-budget quotas, dialogue tags, multimodal references, and asset file checks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "manifest_path": {"type": "string", "description": "Path to manifest.json"},
                "skip_files": {"type": "boolean", "default": False, "description": "Skip checking referenced asset files on disk"},
            },
            "required": ["manifest_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "render_pipeline",
        "description": "Render manifest video shots via OpenAI-compatible /v1/videos API (defaults to dry_run=true for safe zero-network payload inspection).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "manifest_path": {"type": "string", "description": "Path to manifest.json"},
                "shots": {
                    "oneOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}],
                    "description": "Optional subset of shot IDs (e.g. 's01,s02' or ['s01', 's02'])",
                },
                "concurrency": {"type": "integer", "minimum": 1, "default": 2, "description": "Max parallel render jobs"},
                "dry_run": {"type": "boolean", "default": True, "description": "Print resolved API payloads without network calls"},
                "model": {"type": "string", "description": "Optional video model ID override"},
                "force": {"type": "boolean", "default": False, "description": "Re-render clips even if already on disk"},
                "schema": {"type": "string", "enum": ["openai", "nested"], "description": "Request body layout override"},
            },
            "required": ["manifest_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "qc_clips",
        "description": "Run automated post-render shot QC via ffprobe/ffmpeg (black/freeze/silence detection and 3-frame contact strips).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "manifest_path": {"type": "string", "description": "Path to manifest.json"},
                "clips_dir": {"type": "string", "description": "Optional directory holding <shot_id>.mp4 clips"},
                "out_dir": {"type": "string", "description": "Optional output directory for qc_report.json and strip images"},
                "strips": {"type": "boolean", "default": True, "description": "Generate 3-frame (10%/50%/90%) QC strip JPEGs"},
            },
            "required": ["manifest_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "build_storyboard",
        "description": "Build a printable HTML Storyboard Studio board from manifest.json.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "manifest_path": {"type": "string", "description": "Path to manifest.json"},
                "output_path": {"type": "string", "description": "Output HTML file path (defaults to storyboard.html beside manifest)"},
                "embed_images": {"type": "boolean", "default": False, "description": "Embed plate images as base64 data URIs"},
                "columns": {"type": "integer", "enum": [2, 3, 4], "default": 3, "description": "Desktop grid column count"},
                "title": {"type": "string", "description": "Optional storyboard title override"},
            },
            "required": ["manifest_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "export_timeline",
        "description": "Export a cinema manifest.json to OpenTimelineIO (.otio), Kdenlive (.kdenlive), Final Cut Pro (.fcpxml), or Premiere Pro FCP7 XML (.xml).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "manifest_path": {"type": "string", "description": "Path to manifest.json"},
                "output_path": {"type": "string", "description": "Output timeline file path"},
                "format": {
                    "type": "string",
                    "enum": ["otio", "kdenlive", "fcpxml", "fcp7xml"],
                    "default": "otio",
                    "description": "Target NLE timeline format",
                },
                "absolute_paths": {"type": "boolean", "default": False, "description": "Use absolute paths / file:// URIs"},
                "no_missing_error": {"type": "boolean", "default": True, "description": "Allow rough-cut export when clips are not yet rendered"},
            },
            "required": ["manifest_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "editing_room_action",
        "description": "Run Open Editing Room non-destructive shot-level V2V actions (split, add-layer, render, reassemble).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["split", "add-layer", "render", "reassemble"],
                    "description": "Editing Room subcommand",
                },
                "args": {
                    "oneOf": [
                        {"type": "array", "items": {"type": "string"}},
                        {"type": "object"},
                        {"type": "string"},
                    ],
                    "description": "CLI args list, shell string, or structured option map (e.g. {session_file, shot, op, prompt})",
                },
                "dry_run": {"type": "boolean", "default": True, "description": "Preview command/payloads without network or destructive mutation"},
            },
            "required": ["action"],
            "additionalProperties": False,
        },
    },
    {
        "name": "lipsync_pipeline",
        "description": "Run Avatar & Lipsync Studio pipeline (portrait + script/audio -> talking presenter video plan or execution).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "portrait": {"type": "string", "description": "Path to portrait/character image plate"},
                "script": {"type": "string", "description": "Spoken dialogue script text"},
                "audio": {"type": "string", "description": "Pre-recorded WAV/MP3 speech audio path"},
                "format": {
                    "type": "string",
                    "enum": ["car-talk", "game-npc", "podcast", "product-demo", "reporter", "vlog"],
                    "default": "vlog",
                    "description": "Presenter format preset",
                },
                "emotion": {
                    "type": "string",
                    "enum": ["excited", "neutral", "serious", "skeptical", "urgent", "warm", "whisper"],
                    "default": "neutral",
                    "description": "Emotion & delivery profile",
                },
                "backend": {
                    "type": "string",
                    "enum": ["native-video", "comfy-latentsync", "comfy-liveportrait"],
                    "default": "native-video",
                    "description": "Execution backend",
                },
                "output": {"type": "string", "description": "Optional output MP4 path"},
                "voice": {"type": "string", "description": "Optional TTS voice ID"},
                "duration": {"type": "integer", "description": "Optional duration in seconds (4..15)"},
                "aspect_ratio": {"type": "string", "description": "Optional aspect ratio override (e.g. 16:9, 9:16)"},
                "driving_video": {"type": "string", "description": "Optional driving video for comfy-liveportrait"},
                "dry_run": {"type": "boolean", "default": True, "description": "Print plan, WPM estimate, and patched JSON without network/GPU calls"},
            },
            "required": ["portrait"],
            "additionalProperties": False,
        },
    },
    {
        "name": "motion_transfer",
        "description": "Run Motion Control & Recast character swap (drive a hero plate with motion video, or recast a subject in video).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "subcommand": {"type": "string", "enum": ["drive", "recast"], "description": "Motion transfer mode"},
                "args": {
                    "oneOf": [
                        {"type": "array", "items": {"type": "string"}},
                        {"type": "object"},
                        {"type": "string"},
                    ],
                    "description": "CLI args list, shell string, or option map (e.g. {character, motion_video} or {source_video, target_character})",
                },
                "dry_run": {"type": "boolean", "default": True, "description": "Print probe summary and patched JSON without network calls"},
            },
            "required": ["subcommand"],
            "additionalProperties": False,
        },
    },
    {
        "name": "render_motion_gfx",
        "description": "Render deterministic code-to-motion graphics (kinetic-title, lower-third, callout-hud) via ffmpeg or HTML.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "template": {
                    "type": "string",
                    "enum": ["kinetic-title", "lower-third", "callout-hud"],
                    "description": "Motion graphic template",
                },
                "args": {
                    "oneOf": [
                        {"type": "array", "items": {"type": "string"}},
                        {"type": "object"},
                        {"type": "string"},
                    ],
                    "description": "CLI args list, shell string, or option map (e.g. {headline, output} or {name, title, output})",
                },
                "dry_run": {"type": "boolean", "default": True, "description": "Print resolved ffmpeg command without executing"},
            },
            "required": ["template"],
            "additionalProperties": False,
        },
    },
    {
        "name": "resolve_bridge",
        "description": "Bridge to DaVinci Resolve Scripting API (status, generate-at-playhead, import-otio, sync-markers) with --mock support.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "subcommand": {
                    "type": "string",
                    "enum": ["status", "generate-at-playhead", "import-otio", "sync-markers"],
                    "description": "Resolve bridge subcommand",
                },
                "mock": {"type": "boolean", "default": False, "description": "Use deterministic simulated Resolve state"},
                "dry_run": {"type": "boolean", "default": True, "description": "Validate without calling render API or mutating Resolve"},
                "args": {
                    "oneOf": [
                        {"type": "array", "items": {"type": "string"}},
                        {"type": "object"},
                        {"type": "string"},
                    ],
                    "description": "Optional CLI args list or option map for the subcommand",
                },
            },
            "required": ["subcommand"],
            "additionalProperties": False,
        },
    },
    {
        "name": "comfy_preflight",
        "description": "Check local or remote ComfyUI /system_stats and /object_info node availability.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "comfy_url": {"type": "string", "description": "ComfyUI base URL (defaults to COMFYUI_URL or http://127.0.0.1:8188)"},
                "nodes": {
                    "oneOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}],
                    "description": "Optional comma-separated node class_types to verify",
                },
                "workflow": {"type": "string", "description": "Optional ComfyUI API workflow JSON path to verify nodes against"},
            },
            "additionalProperties": False,
        },
    },
]

TOOL_HANDLERS = {
    "validate_manifest": _handle_validate_manifest,
    "render_pipeline": _handle_render_pipeline,
    "qc_clips": _handle_qc_clips,
    "build_storyboard": _handle_build_storyboard,
    "export_timeline": _handle_export_timeline,
    "editing_room_action": _handle_editing_room_action,
    "lipsync_pipeline": _handle_lipsync_pipeline,
    "motion_transfer": _handle_motion_transfer,
    "render_motion_gfx": _handle_render_motion_gfx,
    "resolve_bridge": _handle_resolve_bridge,
    "comfy_preflight": _handle_comfy_preflight,
}


def _jsonrpc_error(req_id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


def _jsonrpc_result(req_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def handle_jsonrpc_message(msg: Any) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 request or notification."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        req_id = msg.get("id") if isinstance(msg, dict) else None
        return _jsonrpc_error(req_id, -32600, "Invalid Request")

    method = msg["method"]
    has_id = "id" in msg
    req_id = msg.get("id")
    params = msg.get("params")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return _jsonrpc_error(req_id, -32602, "Invalid params: expected object") if has_id else None

    # Notifications (no id, or MCP notifications/*) produce no response.
    if not has_id or method.startswith("notifications/"):
        LOG.debug("Received notification: %s", method)
        return None

    if method == "initialize":
        requested = params.get("protocolVersion")
        negotiated = requested if requested in SUPPORTED_PROTOCOLS else SUPPORTED_PROTOCOLS[0]
        return _jsonrpc_result(
            req_id,
            {
                "protocolVersion": negotiated,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                },
                "serverInfo": {
                    "name": SERVER_NAME,
                    "version": SERVER_VERSION,
                },
                "instructions": (
                    f"{SERVER_NAME} local MCP server: zero-cost cinema direction, manifest validation, "
                    "storyboard generation, NLE export (.otio/.kdenlive/.fcpxml/.xml), Editing Room V2V, "
                    "lipsync, motion transfer, motion graphics, Resolve bridge, and ComfyUI preflight."
                ),
            },
        )

    if method == "ping":
        return _jsonrpc_result(req_id, {})

    if method == "tools/list":
        return _jsonrpc_result(req_id, {"tools": TOOL_DEFINITIONS})

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(tool_name, str) or tool_name not in TOOL_HANDLERS:
            return _jsonrpc_error(req_id, -32602, f"Unknown tool: {tool_name!r}")
        if not isinstance(arguments, dict):
            return _jsonrpc_error(req_id, -32602, "Tool arguments must be a JSON object")
        try:
            result = TOOL_HANDLERS[tool_name](arguments)
        except Exception as exc:
            LOG.exception("Unhandled error in tool %s", tool_name)
            result = _tool_result({"ok": False, "error": str(exc)}, True)
        return _jsonrpc_result(req_id, result)

    if method == "resources/list":
        resources = [
            {k: v for k, v in item.items() if not k.startswith("_")}
            for item in discover_skill_resources()
        ]
        return _jsonrpc_result(req_id, {"resources": resources})

    if method == "resources/read":
        uri = params.get("uri")
        if not isinstance(uri, str) or not uri:
            return _jsonrpc_error(req_id, -32602, "Invalid params: uri is required")
        for item in discover_skill_resources():
            if item["uri"] == uri:
                text = Path(item["_path"]).read_text(encoding="utf-8", errors="replace")
                return _jsonrpc_result(
                    req_id,
                    {
                        "contents": [
                            {
                                "uri": uri,
                                "mimeType": "text/markdown",
                                "text": text,
                            }
                        ]
                    },
                )
        return _jsonrpc_error(req_id, -32002, f"Resource not found: {uri}", {"uri": uri})

    return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")


def process_payload(payload: Any) -> Any:
    """Handle single JSON-RPC object or batch array; returns None if only notifications."""
    if isinstance(payload, list):
        if not payload:
            return _jsonrpc_error(None, -32600, "Invalid Request: empty batch")
        responses = []
        for item in payload:
            resp = handle_jsonrpc_message(item)
            if resp is not None:
                responses.append(resp)
        return responses if responses else None
    return handle_jsonrpc_message(payload)


def run_stdio() -> int:
    """Run newline-delimited JSON-RPC 2.0 over stdin/stdout."""
    LOG.info("Starting %s MCP stdio transport", SERVER_NAME)
    stdin_buf = sys.stdin.buffer
    stdout_buf = sys.stdout.buffer

    while True:
        raw_line = stdin_buf.readline()
        if not raw_line:
            break
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            resp: Any = _jsonrpc_error(None, -32700, f"Parse error: {exc}")
        else:
            resp = process_payload(payload)

        if resp is not None:
            encoded = (json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8")
            stdout_buf.write(encoded)
            stdout_buf.flush()

    LOG.info("EOF on stdin; exiting stdio transport")
    return 0


def _is_localhost_host(host_header: str) -> bool:
    if not host_header:
        return True
    parsed = urlparse(f"http://{host_header}")
    hostname = (parsed.hostname or "").lower()
    return hostname in ("127.0.0.1", "localhost", "::1")


def _allowed_cors_origin(origin: str | None) -> str | None:
    if not origin:
        return None
    parsed = urlparse(origin)
    if parsed.scheme in ("http", "https") and (parsed.hostname or "").lower() in ("127.0.0.1", "localhost", "::1"):
        return origin
    return None


def make_http_handler(session_id: str) -> type[BaseHTTPRequestHandler]:
    class MCPHTTPHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            LOG.info("HTTP %s - %s", self.address_string(), fmt % args)

        def _send_cors_headers(self) -> bool:
            origin = self.headers.get("Origin")
            if origin:
                allowed = _allowed_cors_origin(origin)
                if not allowed:
                    return False
                self.send_header("Access-Control-Allow-Origin", allowed)
                self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header(
                "Access-Control-Allow-Headers",
                "Content-Type, Accept, Mcp-Session-Id, MCP-Protocol-Version",
            )
            return True

        def _write_json(self, status: int, body: Any) -> None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            if not self._send_cors_headers():
                pass
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Mcp-Session-Id", session_id)
            self.end_headers()
            self.wfile.write(data)

        def do_OPTIONS(self) -> None:
            origin = self.headers.get("Origin")
            if origin and not _allowed_cors_origin(origin):
                self.send_error(HTTPStatus.FORBIDDEN, "Origin not allowed")
                return
            self.send_response(HTTPStatus.NO_CONTENT)
            self._send_cors_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:
            if not _is_localhost_host(self.headers.get("Host", "")):
                self.send_error(HTTPStatus.FORBIDDEN, "Invalid Host header")
                return
            path = urlparse(self.path).path
            if path == "/health":
                self._write_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "server": SERVER_NAME,
                        "version": SERVER_VERSION,
                        "protocolVersions": list(SUPPORTED_PROTOCOLS),
                        "tools": len(TOOL_DEFINITIONS),
                        "resources": len(discover_skill_resources()),
                    },
                )
                return
            if path == "/mcp":
                self._write_json(
                    HTTPStatus.METHOD_NOT_ALLOWED,
                    {"error": "Use POST /mcp for JSON-RPC requests"},
                )
                return
            self._write_json(HTTPStatus.NOT_FOUND, {"error": f"Not found: {path}"})

        def do_POST(self) -> None:
            if not _is_localhost_host(self.headers.get("Host", "")):
                self.send_error(HTTPStatus.FORBIDDEN, "Invalid Host header")
                return
            origin = self.headers.get("Origin")
            if origin and not _allowed_cors_origin(origin):
                self.send_error(HTTPStatus.FORBIDDEN, "Origin not allowed")
                return
            path = urlparse(self.path).path
            if path != "/mcp":
                self._write_json(HTTPStatus.NOT_FOUND, {"error": f"Not found: {path}"})
                return

            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                self._write_json(HTTPStatus.BAD_REQUEST, _jsonrpc_error(None, -32700, "Invalid Content-Length"))
                return
            if length < 0 or length > MAX_HTTP_BODY_BYTES:
                self._write_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, _jsonrpc_error(None, -32600, "Payload too large"))
                return

            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._write_json(HTTPStatus.BAD_REQUEST, _jsonrpc_error(None, -32700, f"Parse error: {exc}"))
                return

            resp = process_payload(payload)
            if resp is None:
                self.send_response(HTTPStatus.ACCEPTED)
                self._send_cors_headers()
                self.send_header("Mcp-Session-Id", session_id)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            self._write_json(HTTPStatus.OK, resp)

    return MCPHTTPHandler


def run_http(host: str, port: int) -> int:
    session_id = uuid.uuid4().hex
    handler_cls = make_http_handler(session_id)
    ThreadingHTTPServer.allow_reuse_address = True
    server = ThreadingHTTPServer((host, port), handler_cls)
    actual_host, actual_port = server.server_address[:2]
    LOG.info("Listening on http://%s:%d (POST /mcp, GET /health)", actual_host, actual_port)

    def _shutdown_handler(signum: int, frame: Any) -> None:
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGTERM, _shutdown_handler)
    except Exception:
        pass

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        LOG.info("Shutting down HTTP MCP server")
    finally:
        server.server_close()
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=f"Unified Local MCP Server for {SERVER_NAME} (Python 3.11+ stdlib only)."
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "http"],
        default="stdio",
        help="MCP transport mode (default: stdio)",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"HTTP bind host (default: {DEFAULT_HOST})",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"HTTP bind port (default: {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--list-tools",
        action="store_true",
        help="Print the JSON tool catalog and exit",
    )
    parser.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        default="WARNING",
        help="Stderr logging level (default: WARNING)",
    )
    return parser


def main() -> int:
    parser = build_arg_parser()
    args = parser.parse_args()

    logging.basicConfig(
        stream=sys.stderr,
        level=getattr(logging, args.log_level),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.list_tools:
        catalog = {
            "server": SERVER_NAME,
            "version": SERVER_VERSION,
            "protocolVersions": list(SUPPORTED_PROTOCOLS),
            "tools": TOOL_DEFINITIONS,
            "resourceCount": len(discover_skill_resources()),
        }
        print(json.dumps(catalog, indent=2, ensure_ascii=False))
        return 0

    if args.transport == "http":
        return run_http(args.host, args.port)
    return run_stdio()


if __name__ == "__main__":
    sys.exit(main())
