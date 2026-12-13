# Antigravity Setup Guide

Install **HeyPuter Audio Studio Multi-Agent MCP** into **Google Antigravity** as a single self-contained plugin bundling the MCP server (`audio-studio`) and an agent skill (`audio-studio/SKILL.md`).

---

## 1. Prerequisites

- Node.js `>= 22.12`, Python `>= 3.12`, `uv`, and FFmpeg installed
- First-time Audio Studio bootstrap completed (once per machine):
  ```bash
  uvx --from ai-audiostudio-mcp ai-audiostudio setup --sparse-checkout --install-chromium
  ```
  *(Or pass `--audio-studio-path "/path/to/everything/src/audio-studio"` if you already have `HeyPuter/everything` cloned.)*

---

## 2. Option A — One-Command Plugin Install (Recommended)

### Using `uvx` (No Git Clone Needed)
```bash
uvx --from ai-audiostudio-mcp ai-audiostudio configure-client antigravity --uvx --write
```
*(If you haven't run `ai-audiostudio setup` yet, this command will automatically prompt for your local `HeyPuter/everything/src/audio-studio` path—or press **Enter** to sparse-clone it—install Playwright Chromium, and write `AUDIO_STUDIO_PATH` directly into `mcp_config.json`.)*

### From a Local Git Checkout
```bash
ai-audiostudio configure-client antigravity --write
```

This installs the complete plugin bundle into:
- **Windows:** `%USERPROFILE%\.gemini\config\plugins\ai-audiostudio\`
- **macOS / Linux:** `~/.gemini/config/plugins/ai-audiostudio/`

Bundle contents:
- `plugin.json` — Antigravity plugin manifest
- `mcp_config.json` — `stdio` MCP server configuration for `audio-studio`
- `skills/audio-studio/SKILL.md` — Agent skill teaching the safe verify → launch headed → working copy → edit → export → QA workflow
- `assets/logo.svg` — Plugin icon

---

## 3. Option B — Download Plugin Zip From GitHub Releases

1. Complete the one-time setup so `uvx` knows where local Audio Studio is installed (or add `"env": { "AUDIO_STUDIO_PATH": "<path-to-src/audio-studio>" }` inside `mcp_config.json`):
   ```bash
   uvx --from ai-audiostudio-mcp ai-audiostudio setup --sparse-checkout --install-chromium
   ```
2. Download `ai-audiostudio-mcp-<version>-antigravity-plugin.zip` from **GitHub Releases**.
3. Extract the `ai-audiostudio/` folder into `~/.gemini/config/plugins/` (`%USERPROFILE%\.gemini\config\plugins\` on Windows).
4. Restart Antigravity (or refresh the **Plugins** panel) and toggle **HeyPuter Audio Studio MCP** on.

---

## 4. Verify in Antigravity

Open a conversation and ask:
> "Verify Audio Studio upstream integrity, launch Audio Studio in headed mode, open `sample.wav`, apply `+3 dB` gain, export a WAV, and run independent QA."
