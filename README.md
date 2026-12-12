# HeyPuter Audio Studio Multi-Agent MCP

A cross-platform (**Windows, macOS, Linux**), local-first, multi-agent [Model Context Protocol (MCP)](https://modelcontextprotocol.io/specification) server that lets AI agents—including **Claude Desktop, ChatGPT, Cursor, VS Code, custom Python agents, and any MCP client**—open, inspect, edit, mix, master, export, and QA-validate audio inside an **unmodified local installation of HeyPuter Audio Studio** (`src/audio-studio` from [`HeyPuter/everything`](https://github.com/HeyPuter/everything)).

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Install in VS Code (GitHub Copilot)](https://img.shields.io/badge/VS%20Code%20%2F%20Copilot-Install%20MCP-007ACC?logo=visualstudiocode)](https://vscode.dev/redirect/mcp/install?name=audio-studio&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22ai-audiostudio-mcp%22%2C%22--transport%22%2C%22stdio%22%2C%22--profile%22%2C%22cursor_vscode%22%5D%7D)
[![Install in VS Code Insiders](https://img.shields.io/badge/VS%20Code%20Insiders-Install%20MCP-24BFA5?logo=visualstudiocode)](https://insiders.vscode.dev/redirect/mcp/install?name=audio-studio&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22ai-audiostudio-mcp%22%2C%22--transport%22%2C%22stdio%22%2C%22--profile%22%2C%22cursor_vscode%22%5D%7D)

---

## Core Guarantees

1. **Zero Modifications to HeyPuter Audio Studio:** `src/audio-studio` is treated as strictly read-only. Every launch verifies `git status --porcelain` and a 703-file canonical SHA-256 manifest (`config/upstream_manifest.json`) before driving the app.
2. **Local-Only by Default:** Audio Studio is served exclusively on `127.0.0.1` (`http://127.0.0.1:5621/`). Non-loopback browser requests (`js.puter.com`, analytics, external CDNs) are aborted at the Playwright route layer by default.
3. **Live-Visible Editing (Headed Chromium by Default):** Chromium launches in a visible window (`browser_mode: headed`) so you can watch AI agents navigate menus, apply DSP effects, mix multitrack stems, and export in real time—with instant human-in-the-loop pause/resume (`audiostudio_pause_for_user` / `audiostudio_resume_after_user`). Opt-in `--headless` is available for CI/automated tests.
4. **Honest Capability Boundaries:** The MCP server exposes **123 tools** covering 100% of the 98 empirically audited Audio Studio capabilities in [`config/audio_studio_capabilities.json`](config/audio_studio_capabilities.json) plus independent QA, backup, and multi-agent coordination tools. Confirmed upstream gaps (`waveform_split`, Ogg Vorbis, VBR MP3) cleanly return `UNSUPPORTED_OPERATION`—no fake placeholders and no silent FFmpeg substitution for Audio Studio edits.
5. **Strict Security & Source File Protection:** No arbitrary JavaScript, shell, or OS command execution tools exist. Source recordings are copied to working copies with timestamped backups and SHA-256 integrity checks. Concurrent agents are serialized via a per-session exclusive write lock.
6. **Clean License Separation:** This integration repository is licensed under **MIT** ([`LICENSE`](LICENSE)). HeyPuter Audio Studio itself is external software licensed under **AGPL-3.0-only**; this repo neither forks nor modifies it.

---

## Prerequisites

- **Node.js** `>= 22.12` and `npm` (to run unmodified local HeyPuter Audio Studio via Vite)
- **Python** `>= 3.12` (recommended package manager: [`uv`](https://docs.astral.sh/uv/))
- **Git**
- **Playwright Chromium** (installed automatically during setup)
- **FFmpeg / ffprobe** (recommended for independent EBU R128 loudness, true-peak, silence detection, and optional explicit external processing)
- **Local HeyPuter Audio Studio checkout:** Either point to an existing local checkout of `HeyPuter/everything/src/audio-studio`, OR let the installer create an optional gitignored sparse checkout under `<INSTALL_ROOT>/upstream/everything`.

---

## Quick Start

### Fastest Path — Install via `uvx` (No Git Clone Needed)

Once published to PyPI, anyone with `uv` + Node.js `>= 22.12` can bootstrap and connect in two commands:

```bash
# 1. One-time local bootstrap (sparse-clones unmodified Audio Studio + installs Playwright Chromium)
uvx --from ai-audiostudio-mcp ai-audiostudio setup --sparse-checkout --install-chromium

# 2. Wire into your AI client (pick one or more)
uvx --from ai-audiostudio-mcp ai-audiostudio configure-client vscode --uvx --write         # GitHub Copilot / VS Code
uvx --from ai-audiostudio-mcp ai-audiostudio configure-client claude_desktop --uvx --write # Claude Desktop
uvx --from ai-audiostudio-mcp ai-audiostudio configure-client antigravity --uvx --write    # Google Antigravity plugin
```

Or download ready-made client bundles from **GitHub Releases**:
- **Claude Desktop:** double-click `ai-audiostudio-mcp-<version>.mcpb`
- **Google Antigravity:** extract `ai-audiostudio-mcp-<version>-antigravity-plugin.zip` into `~/.gemini/config/plugins/`
- **VS Code / GitHub Copilot:** click the **Install in VS Code** badge above

### Alternative — Clone and Install From Source

**Windows (PowerShell):**
```powershell
git clone <repo-url> "Audio Studio Multi-Agent MCP"
cd "Audio Studio Multi-Agent MCP"
.\scripts\windows\install.ps1
```

**macOS / Linux (Bash/Zsh):**
```bash
git clone <repo-url> "Audio Studio Multi-Agent MCP"
cd "Audio Studio Multi-Agent MCP"
chmod +x scripts/unix/*.sh
./scripts/unix/install.sh
```

Or install manually with `uv` or `pip`:
```bash
uv sync --python 3.12
uv run playwright install chromium
uv run ai-audiostudio install
```

During `install`, the CLI detects your OS/architecture and prompts for:
- `<INSTALL_ROOT>` (defaults to the repository root)
- `<AUDIO_STUDIO_PATH>` (path to your existing local `HeyPuter/everything/src/audio-studio`, or press Enter to perform an optional sparse checkout of `src/audio-studio` and `dev`)

Non-interactive example:
```bash
ai-audiostudio install --non-interactive --audio-studio-path "/path/to/everything/src/audio-studio"
```

All paths—including directories containing spaces—are quoted safely across Windows, macOS, and Linux. Local configuration is written to gitignored `config/settings.yaml`.

### 2. Run Diagnostics & Drift Verification

```bash
# Check environment, upstream integrity, and local server readiness
ai-audiostudio diagnose

# Launch headed Chromium and verify live UI selectors & commands match pinned upstream commit
ai-audiostudio check-drift
```

### 3. Connect Your AI / MCP Client

Generate an OS- and path-accurate configuration snippet automatically:

```bash
ai-audiostudio configure-client claude_desktop
ai-audiostudio configure-client cursor
ai-audiostudio configure-client vscode
ai-audiostudio configure-client python_agent
ai-audiostudio configure-client generic_mcp
ai-audiostudio configure-client chatgpt_remote
```

Add `--write` to merge the snippet into your client's standard config file (or `--output <path>` to write to a specific path).

Detailed per-client guides:
- [GitHub Copilot (VS Code) & Cursor](docs/client-setup/cursor-vscode.md)
- [Claude Desktop (Windows, macOS, Linux + `.mcpb`)](docs/client-setup/claude-desktop.md)
- [Google Antigravity (Plugin Bundle)](docs/client-setup/antigravity.md)
- [ChatGPT (Streamable HTTP + TLS Tunnel)](docs/client-setup/chatgpt.md)
- [Custom Python Agents](docs/client-setup/python-agents.md)
- [Generic MCP Clients](docs/client-setup/generic-mcp.md)

---

## CLI & MCP Entry Points

Installed via PEP 621 `pyproject.toml`:

| Entry Point | Purpose |
| :--- | :--- |
| `ai-audiostudio` | Management CLI (`discover`, `install`, `start`, `stop`, `diagnose`, `check-drift`, `configure-client`, `update`, `uninstall`) |
| `ai-audiostudio-mcp` | MCP server (`--transport stdio` default; optional `--transport streamable-http --enable-http` bound strictly to `127.0.0.1` with Bearer auth + `Origin`/`Host` validation) |

Thin platform wrapper scripts are available in `scripts/windows/*.ps1` and `scripts/unix/*.sh`.

---

## Architecture & Documentation

- [Architecture & Live Browser Bridge](docs/architecture.md)
- [ADR-001: Integration Route Decision](docs/adr-001-integration-route.md)
- [Audited Capability Matrix (98 Operations)](docs/audio-studio-capability-matrix.md)
- [Upstream Integrity & Drift Management](docs/upstream-integrity-and-drift.md)
- [Security Model & Remote Hardening](docs/security.md)
- [Multi-Agent Workflows & Human-in-the-Loop](docs/workflows.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Backup & Restore](docs/operations/backup-and-restore.md)
- [Update & Uninstall](docs/operations/update-and-uninstall.md)
- [Compatibility Report](reports/COMPATIBILITY_REPORT.md)
- [Test Report](reports/TEST_REPORT.md)
- [Contributing Guide](CONTRIBUTING.md)

---

## Development & Testing

```bash
uv sync --extra dev --python 3.12
uv run ruff check src tests scripts
uv run mypy src/ai_audiostudio
uv run pytest tests/unit tests/contract tests/integration -v

# Live headed E2E & drift tests (requires configured <AUDIO_STUDIO_PATH> & Chromium)
uv run pytest tests/drift tests/e2e_audiostudio -v

# Opt-in headless E2E for CI environments without a desktop display
AUDIO_STUDIO_TEST_HEADLESS=1 uv run pytest tests/drift tests/e2e_audiostudio -v
```
