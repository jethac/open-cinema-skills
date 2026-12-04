---
name: mcp-server
description: |
  Run the zero-dependency local Model Context Protocol (MCP) server for
  open-cinema-skills via scripts/mcp_server.py (Python 3.11+ stdlib only).
  Exposes 11 cinema production tools (validate_manifest, render_pipeline,
  qc_clips, build_storyboard, export_timeline, editing_room_action,
  lipsync_pipeline, motion_transfer, render_motion_gfx, resolve_bridge,
  comfy_preflight) and every skills/*/SKILL.md as skill:// resources over
  stdio or Streamable HTTP (POST /mcp + GET /health).
argument-hint: "[--transport stdio|http --host 127.0.0.1 --port 8770 | --list-tools]"
---

# Unified Local MCP Server (`open-cinema-skills`)

Expose the full `open-cinema-skills` cinema pipeline to any MCP-compatible AI client (Claude Desktop, Cursor, Antigravity, Codex, OpenCode) at **$0 overhead** using **Python 3.11+ stdlib only** — zero `pip install mcp` required.

Read [client-configs.md](references/client-configs.md) for copy-pasteable JSON/TOML configuration snippets across all five MCP clients (both stdio and Streamable HTTP modes).

## 1. Quick Start

```bash
# Inspect the full JSON tool catalog and exit
python scripts/mcp_server.py --list-tools

# Start stdio transport (default for desktop/CLI MCP clients; logs strictly to stderr)
python scripts/mcp_server.py --transport stdio

# Start Streamable HTTP transport (POST /mcp + GET /health)
python scripts/mcp_server.py --transport http --host 127.0.0.1 --port 8770
```

### Protocol & Transport Guarantees

- **MCP Protocol Versions**: Negotiates `2025-03-26` and `2024-11-05` cleanly (`initialize`, `notifications/initialized`, `ping`, `tools/list`, `tools/call`, `resources/list`, `resources/read`).
- **Clean `stdio` Framing**: Reads/writes UTF-8 newline-delimited JSON-RPC 2.0 on stdin/stdout while routing all diagnostics strictly to `stderr`.
- **Safe `http` Binding**: Uses `ThreadingHTTPServer` bound to `127.0.0.1` by default, validates `Host` and `Origin` headers against localhost to prevent DNS-rebinding/cross-origin abuse, and exposes `GET /health` + `POST /mcp`.
- **Dynamic Skill Resources**: Automatically discovers every `skills/*/SKILL.md` and exposes it at `skill://open-cinema-skills/<skill-name>` (`text/markdown`) so clients can load detailed skill instructions on demand.

## 2. Available MCP Tools (11 Tools)

| Tool | Backing Script | Key Parameters & Safety Defaults |
|---|---|---|
| `validate_manifest` | `scripts/validate_manifest.py` | `manifest_path`, `skip_files` |
| `render_pipeline` | `scripts/render_pipeline.py` | `manifest_path`, `shots`, `concurrency`, `dry_run=true` |
| `qc_clips` | `scripts/qc_clips.py` | `manifest_path`, `clips_dir`, `out_dir`, `strips=true` |
| `build_storyboard` | `scripts/build_storyboard.py` | `manifest_path`, `output_path`, `embed_images` |
| `export_timeline` | `scripts/export_otio.py` / `kdenlive_bridge.py` | `manifest_path`, `output_path`, `format` (`otio\|kdenlive\|fcpxml\|fcp7xml`) |
| `editing_room_action` | `scripts/editing_room.py` | `action` (`split\|add-layer\|render\|reassemble`), `args`, `dry_run=true` |
| `lipsync_pipeline` | `scripts/lipsync_pipeline.py` | `portrait`, `script`, `audio`, `format`, `emotion`, `backend`, `dry_run=true` |
| `motion_transfer` | `scripts/motion_transfer.py` | `subcommand` (`drive\|recast`), `args`, `dry_run=true` |
| `render_motion_gfx` | `scripts/render_motion_gfx.py` | `template` (`kinetic-title\|lower-third\|callout-hud`), `args`, `dry_run=true` |
| `resolve_bridge` | `scripts/resolve_bridge.py` | `subcommand` (`status\|generate-at-playhead\|import-otio\|sync-markers`), `mock`, `dry_run=true` |
| `comfy_preflight` | `scripts/comfy_runner.py --preflight` | `comfy_url`, `nodes`, `workflow` |

> **Safe-by-default execution**: Tools that trigger video generation, GPU workflows, or destructive edits (`render_pipeline`, `editing_room_action`, `lipsync_pipeline`, `motion_transfer`, `render_motion_gfx`, `resolve_bridge`) default to `dry_run: true`. Pass `dry_run: false` explicitly when ready to render or mutate files.

## 3. Health & Diagnostics

When running over Streamable HTTP:

```bash
curl http://127.0.0.1:8770/health
```

Returns `200 OK` with server version, supported protocol versions, tool count, and discovered skill resource count.
