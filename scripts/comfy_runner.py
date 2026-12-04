#!/usr/bin/env python3
"""Stdlib-only ComfyUI API runner for open-cinema-skills post-production and local generation workflows.

Supports:
  - --preflight: verifies /system_stats and /object_info node availability
  - --dry-run: validates workflow graph structure, applies --set overrides, prints patched JSON without network calls
  - Live execution: multipart upload via POST /upload/image, queue POST /prompt, poll GET /history/{id}, download GET /view
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

DEFAULT_COMFYUI_URL = "http://127.0.0.1:8188"

POSTPROD_NODE_GROUPS: dict[str, list[str]] = {
    "core": ["CheckpointLoaderSimple", "CLIPTextEncode", "KSampler", "VAEEncode", "VAEDecode"],
    "video_io": ["VHS_LoadVideo", "VHS_VideoCombine"],
    "seedvr2_upscale": ["SeedVR2LoadDiTModel", "SeedVR2LoadVAEModel", "SeedVR2VideoUpscaler"],
    "video_inpaint": ["DownloadAndLoadSAM2Model", "Sam2Segmentation", "ProPainterInpaint"],
    "video_relight": ["LoadAndApplyICLightUnet", "LightSource", "ICLightConditioning"],
}

LOADER_NODE_FIELDS: dict[str, str] = {
    "VHS_LoadVideo": "video",
    "LoadVideo": "file",
    "LoadImage": "image",
    "LoadImageMask": "image",
}


def load_dotenv(start_dir: Path) -> None:
    """Load environment variables from .env in start_dir or repo root if not already set."""
    for candidate in (start_dir / ".env", Path(__file__).resolve().parent.parent / ".env"):
        if candidate.exists():
            for line in candidate.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def resolve_comfy_url(cli_url: str | None) -> str:
    """Resolve ComfyUI base URL from --url, COMFYUI_URL env var, or localhost default."""
    url = (cli_url or os.environ.get("COMFYUI_URL") or DEFAULT_COMFYUI_URL).strip()
    return url.rstrip("/")


def http_get_json(url: str, timeout: int = 30) -> Any:
    """Perform HTTP GET and parse JSON response."""
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GET {url} failed with HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to reach ComfyUI at {url}: {exc.reason}") from exc


def http_post_json(url: str, payload: dict[str, Any], timeout: int = 60) -> Any:
    """Perform HTTP POST with JSON payload and return parsed JSON."""
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"POST {url} failed with HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to reach ComfyUI at {url}: {exc.reason}") from exc


def http_upload_multipart(
    base_url: str,
    file_path: Path,
    upload_type: str = "input",
    overwrite: bool = True,
    timeout: int = 180,
) -> dict[str, Any]:
    """Upload an image or video to ComfyUI POST /upload/image via stdlib multipart/form-data."""
    if not file_path.is_file():
        raise FileNotFoundError(f"Input file not found: {file_path}")

    boundary = f"----OpenCinemaBoundary{uuid.uuid4().hex}"
    mime_type, _ = mimetypes.guess_type(file_path.name)
    if not mime_type:
        mime_type = "application/octet-stream"

    file_bytes = file_path.read_bytes()
    parts: list[bytes] = []

    def add_field(name: str, value: str) -> None:
        parts.append(f"--{boundary}\r\n".encode("utf-8"))
        parts.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        parts.append(f"{value}\r\n".encode("utf-8"))

    add_field("type", upload_type)
    add_field("overwrite", "true" if overwrite else "false")

    parts.append(f"--{boundary}\r\n".encode("utf-8"))
    parts.append(
        f'Content-Disposition: form-data; name="image"; filename="{file_path.name}"\r\n'.encode("utf-8")
    )
    parts.append(f"Content-Type: {mime_type}\r\n\r\n".encode("utf-8"))
    parts.append(file_bytes)
    parts.append(b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))

    body = b"".join(parts)
    url = f"{base_url}/upload/image"
    headers = {
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Content-Length": str(len(body)),
    }
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"POST {url} upload failed with HTTP {exc.code}: {err_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to upload to {url}: {exc.reason}") from exc


def download_view_file(
    base_url: str,
    filename: str,
    subfolder: str,
    file_type: str,
    timeout: int = 180,
) -> bytes:
    """Download a generated output asset via GET /view."""
    query = urllib.parse.urlencode(
        {
            "filename": filename,
            "subfolder": subfolder or "",
            "type": file_type or "output",
        }
    )
    url = f"{base_url}/view?{query}"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GET {url} failed with HTTP {exc.code}: {err_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Failed to download output from {url}: {exc.reason}") from exc


def load_workflow(path: Path) -> dict[str, Any]:
    """Load a ComfyUI API-format workflow JSON file."""
    if not path.is_file():
        raise FileNotFoundError(f"Workflow file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "prompt" in data and isinstance(data["prompt"], dict):
        data = data["prompt"]
    if not isinstance(data, dict):
        raise ValueError(f"Workflow {path} must be a JSON object mapping node IDs to node definitions.")
    return data


def validate_workflow_graph(workflow: dict[str, Any]) -> list[str]:
    """Validate ComfyUI API-format graph structure and link integrity; return sorted class_types."""
    if not workflow:
        raise ValueError("Workflow graph is empty.")

    node_ids = set(workflow.keys())
    class_types: set[str] = set()
    adjacency: dict[str, list[str]] = {nid: [] for nid in node_ids}

    for nid, node in workflow.items():
        if not isinstance(node, dict):
            raise ValueError(f"Node '{nid}' must be a JSON object.")
        ctype = node.get("class_type")
        if not isinstance(ctype, str) or not ctype.strip():
            raise ValueError(f"Node '{nid}' is missing a valid 'class_type' string.")
        class_types.add(ctype)

        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            raise ValueError(f"Node '{nid}' ({ctype}) must contain an 'inputs' object.")

        for field, val in inputs.items():
            if isinstance(val, list):
                if len(val) != 2 or not isinstance(val[0], str) or not isinstance(val[1], int):
                    raise ValueError(
                        f"Node '{nid}.{field}' has invalid link {val!r}; expected [\"src_node_id\", slot_int]."
                    )
                src_id = val[0]
                if src_id not in node_ids:
                    raise ValueError(
                        f"Node '{nid}.{field}' references missing source node '{src_id}'."
                    )
                if src_id == nid:
                    raise ValueError(f"Node '{nid}.{field}' has a self-loop.")
                adjacency[src_id].append(nid)

    # Cycle detection (Kahn / DFS coloring)
    state: dict[str, int] = {}  # 0/absent=unvisited, 1=visiting, 2=done

    def dfs(u: str) -> None:
        state[u] = 1
        for v in adjacency[u]:
            st = state.get(v, 0)
            if st == 1:
                raise ValueError(f"Workflow graph contains a cycle involving node '{u}' -> '{v}'.")
            if st == 0:
                dfs(v)
        state[u] = 2

    for nid in node_ids:
        if state.get(nid, 0) == 0:
            dfs(nid)

    return sorted(class_types)


def parse_typed_value(raw: str) -> Any:
    """Parse CLI --set value into bool, int, float, JSON list/dict, or string."""
    lowered = raw.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if lowered == "null":
        return None
    if (raw.startswith("{") and raw.endswith("}")) or (raw.startswith("[") and raw.endswith("]")):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        pass
    return raw


def resolve_node_id(workflow: dict[str, Any], selector: str) -> str:
    """Resolve a node selector by exact ID or case-insensitive _meta.title."""
    if selector in workflow:
        return selector
    matches = [
        nid
        for nid, node in workflow.items()
        if isinstance(node, dict)
        and isinstance(node.get("_meta"), dict)
        and str(node["_meta"].get("title", "")).strip().lower() == selector.strip().lower()
    ]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(f"Ambiguous node title '{selector}' matched IDs {matches}.")
    raise KeyError(f"Node '{selector}' not found in workflow (available IDs: {sorted(workflow.keys())}).")


def apply_overrides(workflow: dict[str, Any], overrides: list[str]) -> None:
    """Apply --set node.field=value (or node.inputs.field=value) overrides in place."""
    for expr in overrides:
        if "=" not in expr:
            raise ValueError(f"Invalid --set '{expr}': expected node.field=value.")
        lhs, raw_val = expr.split("=", 1)
        parts = lhs.split(".")
        if len(parts) == 2:
            node_sel, field = parts
        elif len(parts) == 3 and parts[1] == "inputs":
            node_sel, _, field = parts
        else:
            raise ValueError(
                f"Invalid --set target '{lhs}': expected node.field=value or node.inputs.field=value."
            )

        nid = resolve_node_id(workflow, node_sel)
        inputs = workflow[nid].setdefault("inputs", {})
        if not isinstance(inputs, dict):
            raise ValueError(f"Node '{nid}' inputs is not an object.")
        existing = inputs.get(field)
        parsed = parse_typed_value(raw_val)
        is_link = (
            isinstance(parsed, list)
            and len(parsed) == 2
            and isinstance(parsed[0], str)
            and isinstance(parsed[1], int)
        )
        if isinstance(existing, str) and not is_link:
            inputs[field] = raw_val
        else:
            inputs[field] = parsed


def inject_uploaded_input(
    workflow: dict[str, Any],
    uploaded_name: str,
    input_node_id: str | None = None,
) -> tuple[str, str]:
    """Inject an uploaded filename into the specified or auto-detected loader node."""
    if input_node_id:
        nid = resolve_node_id(workflow, input_node_id)
        ctype = workflow[nid].get("class_type", "")
        field = LOADER_NODE_FIELDS.get(ctype)
        if not field:
            inputs = workflow[nid].get("inputs", {})
            for candidate in ("video", "image", "file"):
                if candidate in inputs:
                    field = candidate
                    break
        if not field:
            raise ValueError(f"Cannot infer input field for node '{nid}' ({ctype}); override with --set.")
        workflow[nid]["inputs"][field] = uploaded_name
        return nid, field

    for nid, node in workflow.items():
        ctype = node.get("class_type", "")
        if ctype in LOADER_NODE_FIELDS:
            field = LOADER_NODE_FIELDS[ctype]
            node["inputs"][field] = uploaded_name
            return nid, field

    raise ValueError(
        "No supported loader node (VHS_LoadVideo, LoadVideo, LoadImage, LoadImageMask) found in workflow."
    )


def run_preflight(base_url: str, workflow_path: Path | None, custom_nodes: list[str]) -> int:
    """Query /system_stats and /object_info to verify ComfyUI server and required custom nodes."""
    print(f"Checking ComfyUI server at {base_url} ...")
    stats = http_get_json(f"{base_url}/system_stats", timeout=15)
    sys_info = stats.get("system", {})
    devices = stats.get("devices", [])

    print(
        f"Server OK | ComfyUI {sys_info.get('comfyui_version', 'unknown')} | "
        f"PyTorch {sys_info.get('pytorch_version', 'unknown')} | "
        f"OS {sys_info.get('os', 'unknown')}"
    )
    for dev in devices:
        vram_gb = float(dev.get("vram_total", 0)) / (1024 ** 3)
        free_gb = float(dev.get("vram_free", 0)) / (1024 ** 3)
        print(
            f"  Device [{dev.get('index', 0)}] {dev.get('name', 'unknown')} "
            f"({dev.get('type', 'unknown')}): {free_gb:.1f} / {vram_gb:.1f} GB free"
        )

    object_info = http_get_json(f"{base_url}/object_info", timeout=30)
    if not isinstance(object_info, dict):
        raise RuntimeError("Unexpected response from /object_info (expected JSON object).")
    available = set(object_info.keys())
    print(f"Registered node types: {len(available)}")

    if workflow_path:
        wf = load_workflow(workflow_path)
        required = validate_workflow_graph(wf)
        missing = [n for n in required if n not in available]
        print(f"\nWorkflow preflight ({workflow_path.name}): {len(required)} required nodes")
        for node_type in required:
            mark = "OK" if node_type in available else "MISSING"
            print(f"  [{mark}] {node_type}")
        if missing:
            print(f"\n[error] Missing {len(missing)} required node(s): {', '.join(missing)}", file=sys.stderr)
            return 1
        print("\nPreflight passed: all workflow nodes are installed.")
        return 0

    if custom_nodes:
        missing = [n for n in custom_nodes if n not in available]
        for node_type in custom_nodes:
            mark = "OK" if node_type in available else "MISSING"
            print(f"  [{mark}] {node_type}")
        return 1 if missing else 0

    print("\nPost-production node pack availability:")
    for group, nodes in POSTPROD_NODE_GROUPS.items():
        present = [n for n in nodes if n in available]
        missing = [n for n in nodes if n not in available]
        status = "READY" if not missing else f"MISSING: {', '.join(missing)}"
        print(f"  - {group}: {len(present)}/{len(nodes)} ({status})")
    return 0


def collect_history_outputs(history_entry: dict[str, Any]) -> list[dict[str, str]]:
    """Extract downloadable output file records from a ComfyUI history entry."""
    outputs = history_entry.get("outputs") or {}
    collected: list[dict[str, str]] = []
    for _nid, node_out in outputs.items():
        if not isinstance(node_out, dict):
            continue
        for media_key in ("videos", "gifs", "images"):
            items = node_out.get(media_key)
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and item.get("filename"):
                        collected.append(
                            {
                                "filename": str(item["filename"]),
                                "subfolder": str(item.get("subfolder") or ""),
                                "type": str(item.get("type") or "output"),
                            }
                        )
    return collected


def wait_for_prompt_outputs(
    base_url: str,
    prompt_id: str,
    poll_interval: float,
    timeout_sec: int,
) -> list[dict[str, str]]:
    """Poll GET /history/{prompt_id} until outputs are ready or an error occurs."""
    deadline = time.monotonic() + timeout_sec
    history_url = f"{base_url}/history/{urllib.parse.quote(prompt_id)}"

    while time.monotonic() < deadline:
        history = http_get_json(history_url, timeout=30)
        entry = history.get(prompt_id) if isinstance(history, dict) else None
        if isinstance(entry, dict):
            status = entry.get("status") or {}
            status_str = str(status.get("status_str") or "")
            if status_str == "error":
                raise RuntimeError(
                    f"ComfyUI execution failed for prompt_id={prompt_id}: {json.dumps(status, indent=2)}"
                )
            files = collect_history_outputs(entry)
            if files or status.get("completed") is True:
                if not files:
                    raise RuntimeError(
                        f"Prompt {prompt_id} completed without downloadable outputs (check VHS save_output=true)."
                    )
                return files
        time.sleep(poll_interval)

    raise TimeoutError(f"Timed out after {timeout_sec}s waiting for prompt_id={prompt_id}.")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run, validate, and preflight ComfyUI API-format workflows over HTTP."
    )
    parser.add_argument(
        "--url",
        default=None,
        help=f"ComfyUI base URL (overrides COMFYUI_URL; default {DEFAULT_COMFYUI_URL}).",
    )
    parser.add_argument(
        "--preflight",
        action="store_true",
        help="Check /system_stats and /object_info node availability and exit.",
    )
    parser.add_argument(
        "--nodes",
        default="",
        help="Comma-separated node class_types to verify with --preflight when --workflow is omitted.",
    )
    parser.add_argument(
        "--workflow",
        default=None,
        help="Path to ComfyUI API-format workflow JSON.",
    )
    parser.add_argument(
        "--input",
        default=None,
        help="Local video/image file to upload to ComfyUI /upload/image and inject into the workflow.",
    )
    parser.add_argument(
        "--input-node",
        default=None,
        help="Explicit node ID or _meta.title receiving --input (auto-detects VHS_LoadVideo/LoadImage by default).",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Local destination file path for downloaded workflow output.",
    )
    parser.add_argument(
        "--set",
        dest="overrides",
        action="append",
        default=[],
        metavar="NODE.FIELD=VALUE",
        help="Override node input field (e.g. --set 4.resolution=1080 or --set 10.seed=123).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate graph, apply --set overrides, and print patched JSON payload without network calls.",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=2.0,
        help="Polling interval in seconds for /history/{prompt_id}. Default: 2.0.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=1800,
        help="Max seconds to wait for workflow completion. Default: 1800.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    load_dotenv(Path.cwd())
    args = parse_args(argv)
    base_url = resolve_comfy_url(args.url)

    try:
        if args.preflight:
            wf_path = Path(args.workflow).resolve() if args.workflow else None
            custom_nodes = [n.strip() for n in args.nodes.split(",") if n.strip()]
            return run_preflight(base_url, wf_path, custom_nodes)

        if not args.workflow:
            raise ValueError("--workflow is required unless --preflight is specified.")

        wf_path = Path(args.workflow).resolve()
        workflow = load_workflow(wf_path)
        apply_overrides(workflow, args.overrides)

        if args.dry_run:
            if args.input:
                input_name = Path(args.input).name
                nid, field = inject_uploaded_input(workflow, input_name, args.input_node)
                print(
                    f"[dry-run] Would upload '{args.input}' -> node {nid}.{field}='{input_name}'",
                    file=sys.stderr,
                )
            class_types = validate_workflow_graph(workflow)
            print(
                f"[dry-run] Graph valid ({len(workflow)} nodes, {len(class_types)} unique class_types): "
                f"{', '.join(class_types)}",
                file=sys.stderr,
            )
            print(json.dumps(workflow, indent=2))
            return 0

        if not args.output:
            raise ValueError("--output is required for live execution (or pass --dry-run).")

        validate_workflow_graph(workflow)

        if args.input:
            in_path = Path(args.input).resolve()
            print(f"Uploading {in_path.name} to {base_url}/upload/image ...")
            up_resp = http_upload_multipart(base_url, in_path)
            up_name = str(up_resp.get("name") or in_path.name)
            subfolder = str(up_resp.get("subfolder") or "")
            comfy_ref = f"{subfolder}/{up_name}" if subfolder else up_name
            nid, field = inject_uploaded_input(workflow, comfy_ref, args.input_node)
            print(f"Injected uploaded input '{comfy_ref}' into node {nid}.{field}")

        client_id = uuid.uuid4().hex
        print(f"Queueing workflow {wf_path.name} on {base_url}/prompt ...")
        prompt_resp = http_post_json(
            f"{base_url}/prompt",
            {"prompt": workflow, "client_id": client_id},
        )
        prompt_id = str(prompt_resp.get("prompt_id") or "")
        if not prompt_id:
            raise RuntimeError(f"ComfyUI /prompt did not return a prompt_id: {prompt_resp}")
        print(f"Queued prompt_id={prompt_id}; polling /history/{prompt_id} ...")

        outputs = wait_for_prompt_outputs(
            base_url=base_url,
            prompt_id=prompt_id,
            poll_interval=args.poll_interval,
            timeout_sec=args.timeout,
        )

        out_path = Path(args.output).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        for idx, rec in enumerate(outputs):
            raw_bytes = download_view_file(
                base_url=base_url,
                filename=rec["filename"],
                subfolder=rec["subfolder"],
                file_type=rec["type"],
            )
            if len(outputs) == 1:
                dest = out_path
            else:
                dest = out_path.with_name(f"{out_path.stem}_{idx + 1:02d}{out_path.suffix}")
            dest.write_bytes(raw_bytes)
            print(f"Saved output ({len(raw_bytes)} bytes) -> {dest}")

        return 0

    except Exception as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
