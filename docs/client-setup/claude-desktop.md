# Claude Desktop Setup Guide

Connect **Claude Desktop** to HeyPuter Audio Studio Multi-Agent MCP over local `stdio` transport.

---

## 1. Prerequisites

- Completed `ai-audiostudio install` (or `scripts/windows/install.ps1` / `scripts/unix/install.sh`)
- Verified `ai-audiostudio diagnose` passes cleanly
- Claude Desktop installed on Windows, macOS, or Linux

---

## 2. Generate Configuration Automatically

Run the built-in config generator:

```bash
# Preview OS-accurate JSON snippet
ai-audiostudio configure-client claude_desktop

# Or merge directly into your Claude Desktop config file
ai-audiostudio configure-client claude_desktop --write
```

---

## 3. Manual Configuration Paths by OS

| OS | Config File Location |
| :--- | :--- |
| **Windows** | `%APPDATA%\Claude\claude_desktop_config.json` |
| **macOS** | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| **Linux** | `~/.config/Claude/claude_desktop_config.json` |

### Windows Example (handles spaces in paths safely)

```json
{
  "mcpServers": {
    "audio-studio": {
      "command": "<INSTALL_ROOT>\\.venv\\Scripts\\ai-audiostudio-mcp.exe",
      "args": [
        "--transport",
        "stdio",
        "--profile",
        "claude_desktop",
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

### macOS / Linux Example

```json
{
  "mcpServers": {
    "audio-studio": {
      "command": "<INSTALL_ROOT>/.venv/bin/ai-audiostudio-mcp",
      "args": [
        "--transport",
        "stdio",
        "--profile",
        "claude_desktop",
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

---

## 4. Verify Connection

1. Fully quit and restart **Claude Desktop**.
2. Open a new chat and check that the `audio-studio` MCP tools appear in the tools/connectors menu.
3. Ask Claude:
   > "Call `audiostudio_launch` to open Audio Studio in headed mode, open `<path-to-wav>` with `audiostudio_open_audio`, apply `+3 dB` via `waveform_adjust_gain`, export with `export_wav`, and run `qa_generate_report`."
4. Watch the visible Chromium window execute the edits live!
