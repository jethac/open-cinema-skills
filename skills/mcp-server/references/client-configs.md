# MCP Client Configuration Recipes

Copy-pasteable configuration snippets for connecting **open-cinema-skills** and **open-studio-skills** local MCP servers to popular AI coding and creative clients.

Replace `/path/to/open-cinema-skills` and `/path/to/open-studio-skills` with the absolute paths where you cloned each repository (use forward slashes `/` even on Windows to avoid JSON/TOML backslash escaping issues).

---

## 1. Claude Desktop (`claude_desktop_config.json`)

- **macOS**: `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Windows**: `%APPDATA%\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "open-cinema": {
      "command": "python",
      "args": [
        "/path/to/open-cinema-skills/scripts/mcp_server.py",
        "--transport",
        "stdio"
      ]
    },
    "open-studio": {
      "command": "python",
      "args": [
        "/path/to/open-studio-skills/scripts/mcp_server.py",
        "--transport",
        "stdio"
      ]
    }
  }
}
```

---

## 2. Cursor (`.cursor/mcp.json` or `~/.cursor/mcp.json`)

```json
{
  "mcpServers": {
    "open-cinema": {
      "command": "python",
      "args": [
        "/path/to/open-cinema-skills/scripts/mcp_server.py",
        "--transport",
        "stdio"
      ]
    },
    "open-studio": {
      "command": "python",
      "args": [
        "/path/to/open-studio-skills/scripts/mcp_server.py",
        "--transport",
        "stdio"
      ]
    }
  }
}
```

For Streamable HTTP mode in Cursor (start `open-cinema` on `8770` and `open-studio` on `8771`):

```json
{
  "mcpServers": {
    "open-cinema-http": {
      "url": "http://127.0.0.1:8770/mcp"
    },
    "open-studio-http": {
      "url": "http://127.0.0.1:8771/mcp"
    }
  }
}
```

---

## 3. Antigravity (`~/.gemini/antigravity/mcp_config.json`)

```json
{
  "mcpServers": {
    "open-cinema": {
      "command": "python",
      "args": [
        "/path/to/open-cinema-skills/scripts/mcp_server.py",
        "--transport",
        "stdio"
      ]
    },
    "open-studio": {
      "command": "python",
      "args": [
        "/path/to/open-studio-skills/scripts/mcp_server.py",
        "--transport",
        "stdio"
      ]
    }
  }
}
```

---

## 4. OpenAI Codex CLI (`~/.codex/config.toml`)

```toml
[mcp_servers.open-cinema]
command = "python"
args = ["/path/to/open-cinema-skills/scripts/mcp_server.py", "--transport", "stdio"]

[mcp_servers.open-studio]
command = "python"
args = ["/path/to/open-studio-skills/scripts/mcp_server.py", "--transport", "stdio"]
```

Or via Streamable HTTP when running both servers locally:

```toml
[mcp_servers.open-cinema]
url = "http://127.0.0.1:8770/mcp"

[mcp_servers.open-studio]
url = "http://127.0.0.1:8771/mcp"
```

---

## 5. OpenCode (`opencode.json` in project root or `~/.config/opencode/opencode.json`)

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "open-cinema": {
      "type": "local",
      "command": [
        "python",
        "/path/to/open-cinema-skills/scripts/mcp_server.py",
        "--transport",
        "stdio"
      ],
      "enabled": true
    },
    "open-studio": {
      "type": "local",
      "command": [
        "python",
        "/path/to/open-studio-skills/scripts/mcp_server.py",
        "--transport",
        "stdio"
      ],
      "enabled": true
    }
  }
}
```

Remote/HTTP variant in `opencode.json`:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "open-cinema-http": {
      "type": "remote",
      "url": "http://127.0.0.1:8770/mcp",
      "enabled": true
    },
    "open-studio-http": {
      "type": "remote",
      "url": "http://127.0.0.1:8771/mcp",
      "enabled": true
    }
  }
}
```

---

## Running Both HTTP Servers Side-by-Side

```bash
# Terminal 1: open-cinema-skills on default port 8770
python /path/to/open-cinema-skills/scripts/mcp_server.py --transport http --host 127.0.0.1 --port 8770

# Terminal 2: open-studio-skills on port 8771
python /path/to/open-studio-skills/scripts/mcp_server.py --transport http --host 127.0.0.1 --port 8771
```
