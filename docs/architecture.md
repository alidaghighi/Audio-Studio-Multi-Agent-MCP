# Architecture

HeyPuter Audio Studio Multi-Agent MCP provides a strictly layered, non-invasive bridge between Model Context Protocol (MCP) clients and an **unmodified local instance of HeyPuter Audio Studio**.

---

## 1. System Topology

```mermaid
flowchart LR
    subgraph Clients["MCP Clients & AI Agents"]
        CD["Claude Desktop (stdio)"]
        CV["Cursor / VS Code (stdio)"]
        PY["Custom Python Agents (stdio)"]
        CG["ChatGPT Remote (Opt-in HTTPS -> 127.0.0.1 HTTP)"]
    end

    subgraph Gateway["ai-audiostudio-mcp (Python 3.12+)"]
        MCP["MCP Server\n98 Tools | Resources | Prompts"]
        SEC["Security & Auth\nProfiles | Keyring | Origin/Host | Audit"]
        COORD["Multi-Agent Coordinator\nExclusive Write Lock | Job Queue | Workflows"]
        OPS["Allowlisted Operation Adapters\nWaveform | Multitrack | FX | Transport | Export"]
        QA["Independent Audio QA Engine\nFFmpeg / ffprobe / soundfile / numpy"]
        BRIDGE["Playwright Browser Bridge\nHeaded Default | Egress Guard | File Bridge"]
        SUP["Local Process Supervisor\nIntegrity Check | Vite on 127.0.0.1:5621"]
    end

    subgraph External["External Read-Only Audio Studio"]
        AS["Unmodified HeyPuter Audio Studio\nhttp://127.0.0.1:5621/"]
    end

    subgraph LocalStorage["Local Workspace (<INSTALL_ROOT>, gitignored)"]
        WS["projects/ | backups/ | exports/"]
        DB["SQLite Audit & Job Store"]
        PROF["Isolated browser-profile/"]
    end

    Clients --> MCP
    MCP --> SEC
    SEC --> COORD
    COORD --> OPS
    COORD --> QA
    OPS --> BRIDGE
    OPS --> WS
    COORD --> DB
    BRIDGE --> PROF
    SUP -->|Read-only integrity verify| AS
    BRIDGE -->|127.0.0.1 loopback only| AS
```

---

## 2. Module Boundaries

| Layer | Package | Responsibility |
| :--- | :--- | :--- |
| **Platform & Config** | `ai_audiostudio.platform_paths`, `settings.py`, `logging_config.py` | Cross-platform path resolution (`Windows`, `macOS`, `Linux`), paths-with-spaces safety, gitignored local `config/settings.yaml`, rotating structured JSON logs. |
| **Storage & Provenance** | `ai_audiostudio.storage` | SQLite (`WAL` mode) tables for sessions, session locks, jobs, job events, file provenance, and append-only audit logs. |
| **Security & Auth** | `ai_audiostudio.security` | OS keyring token storage (`keyring` with owner-only fallback), client profile RBAC, confirmation gates for destructive actions, `Origin`/`Host` validation, and structured audit trail. |
| **Workspace & Backups** | `ai_audiostudio.files` | Path canonicalization, traversal rejection, SHA-256 verification, working-copy creation, and timestamped rollback checkpoints. |
| **Upstream Integrity & Capabilities** | `ai_audiostudio.audiostudio` | Read-only verification against `config/upstream_manifest.json` (703 canonical Git HEAD SHA-256 blobs), 98-operation `CapabilityMatrix`, live drift detector (`UPSTREAM_UI_DRIFT_DETECTED`), and operation adapters. |
| **Live Browser Bridge** | `ai_audiostudio.bridge` | Local Vite supervisor (`127.0.0.1:5621`), isolated Playwright Chromium manager (**headed by default**), strict loopback network egress guard, file upload/download bridge, crash/dialog listeners, and read-only DOM/state observer. |
| **Audio QA & External Engine** | `ai_audiostudio.audio` | Independent decode/metadata inspection (`ffprobe`/`soundfile`), EBU R128 loudness (`ebur128`), sample peak, clipping count, silence intervals (`silencedetect`), stereo correlation, mono compatibility, and explicit opt-in FFmpeg processing (`external_audio_process`). |
| **Multi-Agent Coordinator** | `ai_audiostudio.coordinator` | Per-session exclusive write lock with heartbeat & stale-lock recovery, live human-in-the-loop pause/resume (`session_pause_for_human` / `session_resume_for_agent`), job scheduler with cancellation & idempotency, and built-in multi-agent workflow templates. |
| **MCP Gateway & CLI** | `ai_audiostudio.mcp`, `cli.py`, `main.py` | Official MCP Python SDK (`FastMCP`) exposing all 98 tools, `audiostudio://` resources, workflow prompts, `stdio` transport (default), and opt-in `streamable-http` transport. |

---

## 3. Data Flow & Execution Route

Per [`docs/adr-001-integration-route.md`](adr-001-integration-route.md), every Audio Studio edit executes through the **Hybrid Route**:

1. **Public UI & File Bridge (Playwright):** File open (`File -> Open from This Device...` / hidden `<input type="file">`), save/export downloads (`page.expect_download()`), panel navigation, and menu interactions.
2. **Allowlisted Runtime API (`window.as`):** Audited, parameterized calls into unmodified Audio Studio's dev-mode `window.as` command registry (e.g., `fx.*`, `mt.*`, `clip.*`, `effectsRack`, `multitrack`, `engine`)—never arbitrary client-supplied JavaScript.
3. **Independent Verification:** Every exported file is hashed (SHA-256) and verified independently via `ffprobe` / `ffmpeg` / `soundfile` / `numpy`, and returned in a provenance envelope recording `tool_route`, `source_sha256`, `output_sha256`, `duration_ms`, and `upstream_commit`.

---

## 4. Headed-by-Default Live Viewing & Human Handoff

- Chromium launches visibly (`browser_mode: headed`) using a dedicated profile directory (`<INSTALL_ROOT>/browser-profile/`, gitignored) so it never touches your personal browser cookies or sessions.
- An optional `step_delay_ms` setting lets you pace multi-step agent edits so you can follow every action visually.
- Calling `audiostudio_pause_for_user` yields exclusive control to the user inside the live Chromium window; calling `audiostudio_resume_after_user` re-reads the current Audio Studio state before the next AI operation continues.
