# Generic MCP Client Setup Guide

Any standard Model Context Protocol (MCP) client supporting **`stdio`** (recommended for local use) or **Streamable HTTP** (opt-in) can connect to HeyPuter Audio Studio Multi-Agent MCP.

---

## 1. Generate Standard MCP Config

```bash
ai-audiostudio configure-client generic_mcp
```

---

## 2. `stdio` Transport (Default & Recommended)

Invoke the console script directly using an argument array (so paths with spaces work on every OS):

- **Windows command:** `<INSTALL_ROOT>\.venv\Scripts\ai-audiostudio-mcp.exe`
- **macOS / Linux command:** `<INSTALL_ROOT>/.venv/bin/ai-audiostudio-mcp`
- **Arguments:**
  ```json
  ["--transport", "stdio", "--profile", "generic_mcp", "--install-root", "<INSTALL_ROOT>"]
  ```
- **Environment variables:**
  - `AI_AUDIOSTUDIO_HOME=<INSTALL_ROOT>`
  - `AUDIO_STUDIO_PATH=<AUDIO_STUDIO_PATH>` (optional if already stored in gitignored `config/settings.yaml`)

> [!NOTE]
> The server writes all operational logs to `stderr` and rotating JSON log files under `<INSTALL_ROOT>/logs/`, keeping `stdout` strictly clean for JSON-RPC MCP framing.

---

## 3. Exposed MCP Primitives

- **Tools (123):** Covers 100% of the 98 audited operations in `config/audio_studio_capabilities.json` plus independent audio QA, backup/checkpointing, and multi-agent workflow coordination tools across session/browser management, project/file I/O, waveform editing, multitrack editing, effects/restoration, transport/markers, export, and explicit external processing.
- **Resources (`audiostudio://`):**
  - `audiostudio://capabilities`
  - `audiostudio://version`
  - `audiostudio://status`
  - `audiostudio://jobs`
  - `audiostudio://audit-log`
  - `audiostudio://workflow-templates`
- **Prompts:** Guided multi-agent templates (`podcast_cleanup_workflow`, `dialogue_edit_workflow`, `multitrack_mixdown_workflow`).

---

## 4. Streamable HTTP Transport (Opt-In)

For clients requiring HTTP instead of `stdio`:

```bash
ai-audiostudio-mcp --transport streamable-http --enable-http --host 127.0.0.1 --port 8765 --profile generic_mcp
```

Send requests to `http://127.0.0.1:8765/mcp` with `Authorization: Bearer <token>` (retrieved from your OS keyring).
