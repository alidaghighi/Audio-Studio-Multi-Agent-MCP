# Cursor & VS Code Setup Guide

Connect **Cursor** or **Visual Studio Code** (Copilot / MCP extension) to HeyPuter Audio Studio Multi-Agent MCP over local `stdio` transport.

---

## 1. Generate Configuration Automatically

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
