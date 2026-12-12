# ChatGPT Setup Guide (Opt-In Remote Streamable HTTP)

Connect **ChatGPT** to HeyPuter Audio Studio Multi-Agent MCP using the MCP **Streamable HTTP** transport behind a TLS-terminating authenticated tunnel.

> [!IMPORTANT]
> **Plan & Transport Prerequisites (Verified Requirements):**
> 1. ChatGPT cloud connectors cannot invoke a local `stdio` subprocess directly; they require a publicly reachable **HTTPS** MCP endpoint speaking **Streamable HTTP**.
> 2. Connecting custom remote MCP servers requires a **ChatGPT plan/workspace and developer/connector feature** that supports Custom MCP Connectors (availability varies by OpenAI account tier and workspace policy).
> 3. By default, `ai-audiostudio-mcp` disables Streamable HTTP for safety. You must opt in explicitly with `--transport streamable-http --enable-http`.

---

## 1. Security Architecture

```text
ChatGPT Cloud -> HTTPS (TLS) -> Cloudflare Tunnel / Tailscale Funnel -> http://127.0.0.1:8765/mcp (Bearer Auth + Origin/Host Check) -> Local Audio Studio (127.0.0.1:5621)
```

- The MCP HTTP server **always binds strictly to `127.0.0.1`** (never `0.0.0.0`).
- Every request requires `Authorization: Bearer <token>` (generated and stored in your OS keyring during `ai-audiostudio install`).
- The `chatgpt_remote` permission profile **denies** destructive operations and external shell/FFmpeg commands by default, restricting exports to your local workspace.
- **Never** expose port `5621` (Audio Studio Vite server) or Chromium CDP externally.

---

## 2. Print Configuration Notes & Start Local Streamable HTTP Server

```bash
ai-audiostudio configure-client chatgpt_remote
```

Start the secured local Streamable HTTP gateway (headed Chromium remains enabled so you can watch ChatGPT edit live on your machine):

**Windows (PowerShell):**
```powershell
.\.venv\Scripts\ai-audiostudio-mcp.exe --transport streamable-http --enable-http --profile chatgpt_remote --host 127.0.0.1 --port 8765
```

**macOS / Linux:**
```bash
./.venv/bin/ai-audiostudio-mcp --transport streamable-http --enable-http --profile chatgpt_remote --host 127.0.0.1 --port 8765
```

---

## 3. Expose Strictly via an Authenticated HTTPS Tunnel

### Option A: Cloudflare Tunnel (`cloudflared`)
```bash
cloudflared tunnel --url http://127.0.0.1:8765
```

### Option B: Tailscale Funnel
```bash
tailscale funnel 8765
```

Use the generated `https://<your-tunnel-host>/mcp` URL when registering the custom MCP connector in ChatGPT, and configure Bearer token authentication using the secret stored in your OS keyring (`service: ai-audiostudio-mcp`, `account: http_bearer_chatgpt_remote`).

---

## 4. Shutdown When Finished

Stop both the tunnel and `ai-audiostudio-mcp` (`Ctrl+C`) as soon as your remote ChatGPT session ends so the remote endpoint is closed when not in use.
