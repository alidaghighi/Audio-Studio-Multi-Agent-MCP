# GitHub Copilot (VS Code) & Cursor Setup Guide

Connect **GitHub Copilot in Visual Studio Code** or **Cursor** to HeyPuter Audio Studio Multi-Agent MCP over local `stdio` transport.

---

## 0. One-Click Install for VS Code / GitHub Copilot (`uvx`)

[![Install in VS Code](https://img.shields.io/badge/VS%20Code%20%2F%20Copilot-Install%20MCP-007ACC?logo=visualstudiocode)](https://vscode.dev/redirect/mcp/install?name=audio-studio&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22ai-audiostudio-mcp%22%2C%22--transport%22%2C%22stdio%22%2C%22--profile%22%2C%22cursor_vscode%22%5D%7D)

Or run the portable `uvx` config generator (no git clone required after `ai-audiostudio setup`):
```bash
uvx --from ai-audiostudio-mcp ai-audiostudio configure-client vscode --uvx --write
uvx --from ai-audiostudio-mcp ai-audiostudio configure-client cursor --uvx --write
```

---

## 1. Generate Configuration Automatically (Local Checkout)

```bash
# Cursor (.cursor/mcp.json)
ai-audiostudio configure-client cursor
ai-audiostudio configure-client cursor --write

# VS Code (.vscode/mcp.json)
ai-audiostudio configure-client vscode
ai-audiostudio configure-client vscode --write
```

---

## 2. Cursor Configuration (`~/.cursor/mcp.json` or `<project>/.cursor/mcp.json`)

**Windows:**
```json
{
  "mcpServers": {
    "audio-studio": {
      "command": "<INSTALL_ROOT>\\.venv\\Scripts\\ai-audiostudio-mcp.exe",
      "args": [
        "--transport",
        "stdio",
        "--profile",
        "cursor_vscode",
        "--install-root",
        "<INSTALL_ROOT>"
      ],
      "env": {
        "AI_AUDIOSTUDIO_HOME": "<INSTALL_ROOT>",
        "AUDIO_STUDIO_PATH": "<AUDIO_STUDIO_PATH>"
      }
    }
  }
}
```

**macOS / Linux:** replace `command` with `<INSTALL_ROOT>/.venv/bin/ai-audiostudio-mcp`.

---

## 3. VS Code Configuration (`.vscode/mcp.json`)

VS Code uses a top-level `"servers"` object with `"type": "stdio"`:

**Windows:**
```json
{
  "servers": {
    "audio-studio": {
      "type": "stdio",
      "command": "<INSTALL_ROOT>\\.venv\\Scripts\\ai-audiostudio-mcp.exe",
      "args": [
        "--transport",
        "stdio",
        "--profile",
        "cursor_vscode",
        "--install-root",
        "<INSTALL_ROOT>"
      ],
      "env": {
        "AI_AUDIOSTUDIO_HOME": "<INSTALL_ROOT>",
        "AUDIO_STUDIO_PATH": "<AUDIO_STUDIO_PATH>"
      }
    }
  }
}
```

**macOS / Linux:** replace `command` with `<INSTALL_ROOT>/.venv/bin/ai-audiostudio-mcp`.

---

## 4. Verify in Editor

- **Cursor:** Open **Settings -> MCP** and confirm `audio-studio` shows green/connected with all 98 tools loaded.
- **VS Code:** Open the Command Palette -> **MCP: List Servers** -> start `audio-studio` and run a tool from Agent mode.
