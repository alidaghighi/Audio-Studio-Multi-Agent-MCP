# Claude Code & OpenAI Codex CLI Setup Guide

Both **Claude Code** (`claude`) and **OpenAI Codex CLI** (`codex`) connect directly over local `stdio` transport—no HTTP server, reverse proxy, or remote tunnel required.

---

## 1. One-Time Local Setup

```bash
uvx --from ai-audiostudio-mcp ai-audiostudio setup --sparse-checkout --install-chromium
```

*(Or pass `--audio-studio-path "/path/to/everything/src/audio-studio"` if you already have `HeyPuter/everything` cloned.)*

---

## 2. Claude Code

### Option A — Native Claude Code CLI (Recommended)
```bash
claude mcp add --transport stdio audio-studio -- uvx ai-audiostudio-mcp --transport stdio --profile claude_desktop
```

### Option B — Generate Project `.mcp.json` Automatically
```bash
# Portable uvx config (no git clone needed)
uvx --from ai-audiostudio-mcp ai-audiostudio configure-client claude_code --uvx --write

# Or local checkout .venv config
ai-audiostudio configure-client claude_code --write
```

Generated `.mcp.json`:
```json
{
  "mcpServers": {
    "audio-studio": {
      "command": "uvx",
      "args": [
        "ai-audiostudio-mcp",
        "--transport",
        "stdio",
        "--profile",
        "claude_desktop"
      ]
    }
  }
}
```

Verify inside Claude Code by running `/mcp`.

---

## 3. OpenAI Codex CLI

### Option A — Native Codex CLI (Recommended)
```bash
codex mcp add audio-studio -- uvx ai-audiostudio-mcp --transport stdio --profile cursor_vscode
```

### Option B — Update `~/.codex/config.toml` Automatically
```bash
# Portable uvx config (merges [mcp_servers.audio-studio] safely into ~/.codex/config.toml)
uvx --from ai-audiostudio-mcp ai-audiostudio configure-client codex --uvx --write

# Or local checkout .venv config
ai-audiostudio configure-client codex --write
```

Config file location:
- **Windows:** `%USERPROFILE%\.codex\config.toml`
- **macOS / Linux:** `~/.codex/config.toml`

Generated TOML section:
```toml
[mcp_servers.audio-studio]
command = "uvx"
args = ["ai-audiostudio-mcp", "--transport", "stdio", "--profile", "cursor_vscode"]
```

Verify inside Codex CLI with `codex mcp list`.
