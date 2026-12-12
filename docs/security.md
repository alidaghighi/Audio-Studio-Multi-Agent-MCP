# Security Model & Remote Hardening

This document defines the threat model, isolation boundaries, and least-privilege controls built into HeyPuter Audio Studio Multi-Agent MCP.

---

## 1. Threat Model & Core Defenses

| Threat | Defense Implemented |
| :--- | :--- |
| **Arbitrary code or OS command execution by an AI agent** | Zero arbitrary JavaScript, shell, PowerShell, or OS command execution tools exist. Every MCP tool maps to an allowlisted, Pydantic-validated operation in `config/audio_studio_capabilities.json`. All subprocess calls use argument lists (`shell=False`). |
| **Path traversal / reading or overwriting sensitive host files** | `ai_audiostudio.files.validation` canonicalizes all paths, blocks `..` escapes, rejects symlinks escaping allowed roots, restricts writes to `<INSTALL_ROOT>/{projects,backups,exports,temp}`, and sanitizes filenames. |
| **Source audio corruption or accidental deletion** | Opening audio copies the source into a managed working copy (`projects/`) and records its SHA-256 hash. Destructive operations (`delete_range`, `overwrite_source`, `remove_track`, `close_unsaved`) require explicit `confirm=true` (and are disabled for untrusted/remote profiles). |
| **Unintended cloud upload or telemetry leakage** | Audio Studio runs strictly on `127.0.0.1:5621`. The Playwright network egress guard (`block_external_egress: true`) aborts all non-loopback HTTP/HTTPS/WebSocket requests (including `https://js.puter.com/v2/` and analytics). |
| **Browser profile / personal cookie exposure** | Playwright launches Chromium with a dedicated isolated profile under gitignored `<INSTALL_ROOT>/browser-profile/`, completely separate from the user's personal Chrome/Edge/Brave profile. |
| **Unauthorized remote CDP access** | Chromium CDP is never exposed to any network interface or external host. Only the local Playwright driver communicates with the browser. |
| **Multi-agent race conditions** | A SQLite-backed per-session exclusive write lock (`SessionLockManager`) serializes all mutating calls with heartbeat leases and stale-lock recovery. |
| **Secret leakage in Git or logs** | Secrets are stored in the OS keyring (`keyring`, with `0600` owner-only fallback). Logs use structured JSON with automatic secret redaction. `.gitignore` excludes `config/settings.yaml`, `.env`, `*.db`, and runtime directories. |

---

## 2. Client Permission Profiles

Configured via `config/permissions.example.yaml` and enforced by `PermissionEngine`:

| Profile | Transport | Mutating Edits | Export | External FFmpeg | Destructive Ops |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `claude_desktop` | `stdio` | Allowed | Allowed | Allowed | Confirmation required |
| `cursor_vscode` | `stdio` | Allowed | Allowed | Allowed | Confirmation required |
| `python_agent` | `stdio` | Allowed | Allowed | Allowed | Confirmation required |
| `generic_mcp` | `stdio` | Allowed | Allowed | Restricted | Denied by default |
| `chatgpt_remote` | `streamable-http` (opt-in) | Allowed (allowlisted) | Allowed (workspace only) | Denied by default | Denied |

---

## 3. Hardening Opt-In Remote Streamable HTTP (ChatGPT & Remote Clients)

By default, **Streamable HTTP is disabled** and `ai-audiostudio-mcp` runs exclusively over local `stdio`.

When explicitly enabled (`--transport streamable-http --enable-http --profile chatgpt_remote`):

1. **Loopback-Only Bind:** The server binds strictly to `127.0.0.1:<port>` (default `8765`), never `0.0.0.0`.
2. **Bearer Token Authentication:** Every request requires `Authorization: Bearer <token>`, compared in constant time against the secret stored in your OS keyring (`http_bearer_chatgpt_remote`).
3. **Host & Origin Validation:** Requests with unexpected `Host` headers (DNS rebinding) or non-allowlisted `Origin` headers are rejected with HTTP `403`.
4. **TLS Termination via Authenticated Tunnel:** Expose the local `127.0.0.1:8765` endpoint only through a TLS-terminating tunnel (such as **Cloudflare Tunnel** or **Tailscale Funnel**). Never port-forward raw HTTP or expose Chromium CDP or the Vite port (`5621`) externally.
5. **Audit Trail:** Every tool invocation, profile, correlation ID, error code, and SHA-256 provenance record is logged to the local SQLite audit store and rotating JSON log (`logs/audit.jsonl`).
