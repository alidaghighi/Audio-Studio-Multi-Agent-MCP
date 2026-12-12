# Update & Uninstall Guide

---

## 1. Updating the Integration Repository

To pull updates to this MCP server repository:

```bash
git pull
uv sync --python 3.12
ai-audiostudio diagnose
```

Check upstream Audio Studio commit alignment without modifying your external Audio Studio checkout:

**Windows:**
```powershell
.\scripts\windows\update.ps1
.\scripts\windows\check_drift.ps1
```

**macOS / Linux:**
```bash
./scripts/unix/update.sh
./scripts/unix/check_drift.sh
```

> [!IMPORTANT]
> `ai-audiostudio update` **never mutates** an externally owned `HeyPuter/everything` checkout. See [`docs/upstream-integrity-and-drift.md`](../upstream-integrity-and-drift.md) for the test-gated workflow when you intentionally pull a newer upstream commit.

---

## 2. Safe Uninstall

Uninstall removes only disposable runtime caches (`browser-profile/`, `temp/`, `logs/`, and optionally `.venv/`). It **strictly preserves**:
- All user source audio files
- `<INSTALL_ROOT>/projects/`
- `<INSTALL_ROOT>/exports/`
- `<INSTALL_ROOT>/backups/`
- Your external `<AUDIO_STUDIO_PATH>` checkout

### Dry Run (Default — Deletes Nothing)

**Windows:**
```powershell
.\scripts\windows\uninstall.ps1
```

**macOS / Linux:**
```bash
./scripts/unix/uninstall.sh
```

### Confirm Cleanup

```bash
# uvx installs: remove browser-profile/, temp/, logs/ (preserves projects/, exports/, backups/)
uvx --from ai-audiostudio-mcp ai-audiostudio uninstall --yes
uv cache clean ai-audiostudio-mcp

# Local checkout: remove browser-profile/, temp/, logs/ (and optionally .venv/)
ai-audiostudio uninstall --yes
ai-audiostudio uninstall --yes --remove-venv
```

### Disconnect From AI Clients

| Client | How to Remove `audio-studio` |
| :--- | :--- |
| **Claude Code** | `claude mcp remove audio-studio` (or remove `"audio-studio"` from `.mcp.json`) |
| **OpenAI Codex CLI** | `codex mcp remove audio-studio` (or remove `[mcp_servers.audio-studio]` from `~/.codex/config.toml`) |
| **GitHub Copilot (VS Code)** | Remove `"audio-studio"` from `.vscode/mcp.json` or VS Code User `mcp.json` |
| **Cursor** | Remove `"audio-studio"` from `~/.cursor/mcp.json` or `<project>/.cursor/mcp.json` |
| **Claude Desktop** | Uninstall in **Settings → Extensions** (for `.mcpb`) or remove `"audio-studio"` from `claude_desktop_config.json` |
| **Google Antigravity** | Uninstall in the **Plugins** panel or delete `~/.gemini/config/plugins/ai-audiostudio/` (`%USERPROFILE%\.gemini\config\plugins\ai-audiostudio\` on Windows) |

*(Optional)* If you enabled remote ChatGPT HTTP mode, remove the `http_bearer_chatgpt_remote` entry under service `ai-audiostudio-mcp` in your OS keyring (Windows Credential Manager / macOS Keychain / Linux Secret Service).
