<div align="center">

<img src="https://raw.githubusercontent.com/alidaghighi/Audio-Studio-Multi-Agent-MCP/main/integrations/antigravity-plugin/assets/logo.svg" alt="Audio Studio Multi-Agent MCP" width="72" height="72" />

# Audio Studio Multi-Agent MCP

**Let AI agents edit, mix, restore, master, and QA-validate audio live inside an unmodified local [HeyPuter Audio Studio](https://github.com/HeyPuter/everything/tree/main/src/audio-studio) over the Model Context Protocol.**

[![PyPI version](https://img.shields.io/pypi/v/ai-audiostudio-mcp?color=2563EB&label=PyPI)](https://pypi.org/project/ai-audiostudio-mcp/)
[![Python 3.12+](https://img.shields.io/pypi/pyversions/ai-audiostudio-mcp?color=0EA5E9)](https://pypi.org/project/ai-audiostudio-mcp/)
[![CI](https://github.com/alidaghighi/Audio-Studio-Multi-Agent-MCP/actions/workflows/ci.yml/badge.svg)](https://github.com/alidaghighi/Audio-Studio-Multi-Agent-MCP/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-10B981.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-6366F1.svg)](#prerequisites)

<br />

[![Install in VS Code (GitHub Copilot)](https://img.shields.io/badge/VS%20Code%20%2F%20Copilot-Install%20MCP-007ACC?style=for-the-badge&logo=visualstudiocode&logoColor=white)](https://vscode.dev/redirect/mcp/install?name=audio-studio&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22ai-audiostudio-mcp%22%2C%22--transport%22%2C%22stdio%22%2C%22--profile%22%2C%22cursor_vscode%22%5D%7D)
[![Install in VS Code Insiders](https://img.shields.io/badge/VS%20Code%20Insiders-Install%20MCP-24BFA5?style=for-the-badge&logo=visualstudiocode&logoColor=white)](https://insiders.vscode.dev/redirect/mcp/install?name=audio-studio&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22ai-audiostudio-mcp%22%2C%22--transport%22%2C%22stdio%22%2C%22--profile%22%2C%22cursor_vscode%22%5D%7D)
[![GitHub Releases](https://img.shields.io/badge/Releases-.mcpb%20%26%20Antigravity%20Plugin-1F2937?style=for-the-badge&logo=github&logoColor=white)](https://github.com/alidaghighi/Audio-Studio-Multi-Agent-MCP/releases)

</div>

---

## Why This Exists

AI assistants can reason about audio workflows, loudness targets, and multitrack arrangements—but normally cannot drive a real DAW safely or transparently.

**Audio Studio Multi-Agent MCP** connects **GitHub Copilot (VS Code), Claude Desktop, Claude Code, OpenAI Codex CLI, Google Antigravity, Cursor, ChatGPT, and custom Python agents** to an **unmodified local HeyPuter Audio Studio** running strictly on `127.0.0.1` inside a **visible headed Chromium window**. You watch every menu action, DSP effect, multitrack mix, and export happen live—with instant pause/resume for manual tweaking, cryptographic source-file protection, and independent FFmpeg/Python QA validation.

### What You Can Ask Your AI Agent

> *"Inspect `interview.wav`, launch Audio Studio in headed mode, apply noise reduction and de-essing, normalize to `-16 LUFS`, export a mastered WAV, and give me an independent EBU R128 loudness and clipping report."*

> *"Create a podcast multitrack session, place `host.wav` on Track 1 and `intro_music.wav` on Track 2 at `-12 dB`, render the mixdown, and export a portable Adobe Audition `.sesx` + Premiere Pro XML package."*

> *"Pause agent control after noise reduction so I can audition and tweak the fade manually in the Audio Studio window, then resume and export."*

---

## Quick Start

### Prerequisites

- **Node.js `>= 22.12`** & `npm` — runs unmodified local HeyPuter Audio Studio
- **[`uv`](https://docs.astral.sh/uv/)** (recommended) or **Python `>= 3.12`** — runs `ai-audiostudio-mcp` via `uvx`
- **Git** — optional sparse checkout of `HeyPuter/everything` (`src/audio-studio` + `dev`)
- **FFmpeg / ffprobe** — independent EBU R128 loudness, true-peak, and silence QA

### 1. One-Time Local Setup

Bootstrap unmodified local HeyPuter Audio Studio and Playwright's Chromium runtime with a single command:

```bash
uvx --from ai-audiostudio-mcp ai-audiostudio setup --sparse-checkout --install-chromium
```

*(Already have `HeyPuter/everything` cloned locally? Pass `--audio-studio-path "/path/to/everything/src/audio-studio"` instead of `--sparse-checkout`.)*

### 2. Connect Your AI Client

| Client | Fastest Setup | Guide |
| :--- | :--- | :--- |
| **GitHub Copilot (VS Code)** | Click the **Install in VS Code** badge above, or run:<br>`uvx --from ai-audiostudio-mcp ai-audiostudio configure-client vscode --uvx --write` | [VS Code & Cursor](docs/client-setup/cursor-vscode.md) |
| **Claude Desktop** | Download & double-click `ai-audiostudio-mcp-*.mcpb` from [Releases](https://github.com/alidaghighi/Audio-Studio-Multi-Agent-MCP/releases), or run:<br>`uvx --from ai-audiostudio-mcp ai-audiostudio configure-client claude_desktop --uvx --write` | [Claude Desktop](docs/client-setup/claude-desktop.md) |
| **Claude Code** | `claude mcp add --transport stdio audio-studio -- uvx ai-audiostudio-mcp --transport stdio --profile claude_desktop` | [Claude Code & Codex](docs/client-setup/claude-code-codex.md) |
| **OpenAI Codex CLI** | `codex mcp add audio-studio -- uvx ai-audiostudio-mcp --transport stdio --profile cursor_vscode` | [Claude Code & Codex](docs/client-setup/claude-code-codex.md) |
| **Google Antigravity** | Install the bundled plugin (MCP server + agent skill):<br>`uvx --from ai-audiostudio-mcp ai-audiostudio configure-client antigravity --uvx --write` | [Antigravity Plugin](docs/client-setup/antigravity.md) |
| **Cursor** | `uvx --from ai-audiostudio-mcp ai-audiostudio configure-client cursor --uvx --write` | [VS Code & Cursor](docs/client-setup/cursor-vscode.md) |
| **ChatGPT (Remote MCP)** | Opt-in local Streamable HTTP (`127.0.0.1:8765`) + Bearer auth + TLS tunnel | [ChatGPT Setup](docs/client-setup/chatgpt.md) |
| **Python / Generic MCP** | Official `mcp` Python SDK over `stdio` (`uvx ai-audiostudio-mcp`) | [Python Agents](docs/client-setup/python-agents.md) · [Generic MCP](docs/client-setup/generic-mcp.md) |

---

## How It Works

```mermaid
flowchart LR
    A["AI Clients\nCopilot · Claude · Antigravity\nCursor · Python Agents"] -->|MCP stdio / opt-in HTTP| B["ai-audiostudio-mcp\n123 Tools · Locks · Audit"]
    B -->|Playwright Bridge\nHeaded Default · Egress Blocked| C["Unmodified Audio Studio\nhttp://127.0.0.1:5621"]
    B -->|Independent Verification| D["FFmpeg / Python QA\nEBU R128 · Peak · Phase · SHA-256"]
    B -->|Working Copies & Checkpoints| E["Protected Workspace\nprojects/ · backups/ · exports/"]
```

---

## Capabilities at a Glance

The MCP server exposes **126 typed, allowlisted tools** (covering **100% of the 101 empirically audited Audio Studio capabilities** in [`config/audio_studio_capabilities.json`](config/audio_studio_capabilities.json) plus independent QA, backup, and multi-agent coordination), **6 `audiostudio://` resources**, and **3 guided workflow prompts**:

| Category | Highlights |
| :--- | :--- |
| **Session & Live Viewing** | Launch/attach headed Chromium (default) or opt-in headless, list & switch open tabs (`f1`–`fN`, `s1`), live action pacing, human pause/resume, upstream integrity & live UI drift verification |
| **Files & Projects** | Source-protected working copies, read-only external audio folders (`ai-audiostudio allow-dir`), timestamped backups, SHA-256 verification, Audio Studio project create/open/save |
| **Waveform Editing** | Gain/amplify, normalize, fade in/out, trim, cut/copy/paste, insert silence, reverse, invert, selection & undo/redo |
| **Multitrack Mixing** | Podcast/music/empty sessions, add/remove tracks, clip placement & editing, track volume/pan/mute/solo, mixdown rendering |
| **DSP Effects & Restoration** | Parametric EQ, compressor, limiter, reverb, delay, pitch/time, noise reduction, de-esser, high/low-pass filters, effects rack |
| **Transport & Markers** | Play/pause/stop/seek, loop control, cue markers & regions |
| **Export & Independent QA** | Native WAV, FLAC, and CBR MP3 exports verified independently via `ffprobe`, EBU R128 (`LUFS` / `LRA` / true peak), clipping, silence, and mono/phase checks; portable **Adobe Audition (`.sesx` v1.9) + Premiere Pro FCP7 XML + Markers CSV** multitrack export (`export_audition_session`) |
| **Multi-Agent Orchestration** | Exclusive per-session write lock with heartbeat & stale-lock recovery, parallel read-only QA, structured handoff manifests, workflow templates |

> **Honest Capability Boundaries:** Confirmed gaps in the pinned Audio Studio commit (`waveform_split`, Ogg Vorbis, and VBR MP3 native export) return `UNSUPPORTED_OPERATION` cleanly—never fake stubs and never silent FFmpeg substitution. Explicit external FFmpeg processing is available only when requested via `external_audio_process`.

---

## Security & Integrity Guarantees

| Guarantee | Enforcement Mechanism |
| :--- | :--- |
| **Zero Modifications to Audio Studio** | Every launch checks `git status --porcelain` and verifies **703 canonical Git HEAD SHA-256 blobs** in [`config/upstream_manifest.json`](config/upstream_manifest.json). |
| **Local-Only & Egress Locked** | Audio Studio binds strictly to `127.0.0.1:5621`. All non-loopback browser requests (`js.puter.com`, analytics, external hosts) are aborted at the Playwright route layer. |
| **No Arbitrary Execution** | Zero arbitrary JS (`eval`), shell, PowerShell, or OS command tools are exposed. All inputs are Pydantic-validated and path-traversal checked. |
| **Source File Protection** | Originals are copied to managed working copies with automatic backups and SHA-256 provenance tracking. Destructive actions require explicit confirmation. |
| **Isolated Browser Profile** | Uses a dedicated profile under `<INSTALL_ROOT>/browser-profile/`, completely separate from your personal browser cookies or sessions. |
| **Multi-Agent Safety** | SQLite-backed exclusive write lock prevents concurrent agents from colliding in the live UI while allowing parallel read-only QA. |

---

<details>
<summary><strong>Install From Source (Windows, macOS, Linux)</strong></summary>

```bash
git clone https://github.com/alidaghighi/Audio-Studio-Multi-Agent-MCP.git
cd Audio-Studio-Multi-Agent-MCP
```

**Windows (PowerShell):**
```powershell
.\scripts\windows\install.ps1
```

**macOS / Linux:**
```bash
chmod +x scripts/unix/*.sh
./scripts/unix/install.sh
```

Or manually with `uv`:
```bash
uv sync --python 3.12
uv run playwright install chromium
uv run ai-audiostudio install
```

</details>

<details>
<summary><strong>CLI Reference & Platform Wrapper Scripts</strong></summary>

Two console scripts are installed with the package:

| Command | Description |
| :--- | :--- |
| `ai-audiostudio` | Management CLI: `setup` / `install`, `allow-dir`, `export-audition`, `discover`, `start`, `stop`, `diagnose`, `check-drift`, `configure-client`, `update`, `uninstall` |
| `ai-audiostudio-mcp` | MCP server (`--transport stdio` default; optional `--transport streamable-http --enable-http` bound to `127.0.0.1` with Bearer auth + `Host`/`Origin` validation) |

Thin cross-platform wrappers are also provided in `scripts/windows/*.ps1` and `scripts/unix/*.sh`.

</details>

<details>
<summary><strong>Development, Quality Gates & Testing</strong></summary>

```bash
uv sync --extra dev --python 3.12
uv run ruff check src tests scripts
uv run mypy src/ai_audiostudio
uv run pytest tests/unit tests/contract tests/integration -v

# Live headed Chromium E2E & drift tests (requires configured local Audio Studio)
uv run pytest tests/drift tests/e2e_audiostudio -v

# Opt-in headless E2E for CI environments without a desktop display
AUDIO_STUDIO_TEST_HEADLESS=1 uv run pytest tests/drift tests/e2e_audiostudio -v
```

</details>

<details>
<summary><strong>Uninstall</strong></summary>

Uninstalling **never deletes** your source audio, `projects/`, `exports/`, `backups/`, or any external `HeyPuter/everything` checkout.

**1. Disconnect from your AI client(s):**

| Client | Removal |
| :--- | :--- |
| **Claude Code** | `claude mcp remove audio-studio` (or remove `"audio-studio"` from `.mcp.json`) |
| **OpenAI Codex CLI** | `codex mcp remove audio-studio` (or remove `[mcp_servers.audio-studio]` from `~/.codex/config.toml`) |
| **GitHub Copilot (VS Code)** | Remove `"audio-studio"` from `.vscode/mcp.json` or User `mcp.json` |
| **Cursor** | Remove `"audio-studio"` from `~/.cursor/mcp.json` or `.cursor/mcp.json` |
| **Claude Desktop** | Remove the `.mcpb` extension in **Settings → Extensions** or remove `"audio-studio"` from `claude_desktop_config.json` |
| **Google Antigravity** | Uninstall **HeyPuter Audio Studio MCP** in **Plugins** or delete `~/.gemini/config/plugins/ai-audiostudio/` |

**2. Clean local runtime caches (`browser-profile/`, `temp/`, `logs/`):**

```bash
# uvx installs (preview first, then confirm with --yes)
uvx --from ai-audiostudio-mcp ai-audiostudio uninstall
uvx --from ai-audiostudio-mcp ai-audiostudio uninstall --yes
uv cache clean ai-audiostudio-mcp

# Source clone installs (Windows / macOS & Linux)
.\scripts\windows\uninstall.ps1 --yes --remove-venv
./scripts/unix/uninstall.sh --yes --remove-venv
```

See [docs/operations/update-and-uninstall.md](docs/operations/update-and-uninstall.md) for full details (including optional OS keyring cleanup).

</details>

---

## Documentation

| Topic | Document |
| :--- | :--- |
| **Architecture & Live Bridge** | [docs/architecture.md](docs/architecture.md) · [ADR-001 Integration Route](docs/adr-001-integration-route.md) |
| **Audited Capability Matrix** | [docs/audio-studio-capability-matrix.md](docs/audio-studio-capability-matrix.md) · [`audio_studio_capabilities.json`](config/audio_studio_capabilities.json) |
| **Upstream Integrity & Drift** | [docs/upstream-integrity-and-drift.md](docs/upstream-integrity-and-drift.md) |
| **Security & Remote Hardening** | [docs/security.md](docs/security.md) |
| **Workflows & Troubleshooting** | [docs/workflows.md](docs/workflows.md) · [docs/troubleshooting.md](docs/troubleshooting.md) |
| **Operations** | [Backup & Restore](docs/operations/backup-and-restore.md) · [Update & Uninstall](docs/operations/update-and-uninstall.md) |
| **Verification Reports** | [Compatibility Report](reports/COMPATIBILITY_REPORT.md) · [Test Report](reports/TEST_REPORT.md) |
| **Contributing** | [CONTRIBUTING.md](CONTRIBUTING.md) |

---

## License

This repository is licensed under the **[MIT License](LICENSE)**.

HeyPuter Audio Studio (`HeyPuter/everything/src/audio-studio`) is separate, external upstream software licensed under `AGPL-3.0-only`. This project neither forks, bundles, nor modifies Audio Studio's source code.
