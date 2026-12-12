# Troubleshooting

Common platform, path, browser, Web Audio, and upstream issues and how to resolve them.

---

## 1. Paths Containing Spaces

**Symptom:** Client fails to launch `ai-audiostudio-mcp` or shell script splits arguments on spaces.  
**Fix:**
- Always generate client configs with `ai-audiostudio configure-client <client>`—it emits JSON arrays (`"command"` and `"args"`) that handle spaces cleanly on Windows, macOS, and Linux.
- In PowerShell, quote paths with `"..."` and invoke via `& $exe @args`.
- In Bash/Zsh, quote variables as `"${VAR}"` and use `"$@"`.

---

## 2. Node.js / Vite Port 5621 Already in Use

**Symptom:** Audio Studio fails to start or `diagnose` reports another process on `127.0.0.1:5621`.  
**Notes:**
- `src/audio-studio/vite.config.js` binds to `127.0.0.1:5621` with `strictPort: true`.
- If unmodified local Audio Studio is already running on `127.0.0.1:5621`, `AudioStudioSupervisor` attaches to it safely without spawning a duplicate Vite process (and will not kill your manually started server on shutdown).
- If a *different* app occupies port `5621`, stop that app and retry `ai-audiostudio start`.

---

## 3. Headed Browser Launch on Headless Linux / SSH / CI

**Symptom:** Chromium fails to open a visible window with `Missing X server or $DISPLAY`.  
**Fix:**
- On desktop Linux/macOS/Windows, ensure you run from an active graphical session so you can watch edits live.
- On headless Linux servers or CI runners, explicitly opt in to headless mode:
  - CLI: `ai-audiostudio diagnose --launch-browser --headless` or `ai-audiostudio check-drift --headless`
  - Environment variable: `AUDIO_STUDIO_BROWSER_MODE=headless` (or `AUDIO_STUDIO_TEST_HEADLESS=1` for E2E tests)
  - Or run under `xvfb-run -a`.

---

## 4. Web Audio Suspended / AudioContext State

**Symptom:** Audio playback or DSP processing stalls because Chromium auto-suspended `AudioContext`.  
**Fix:**
- The browser bridge automatically performs a trusted user gesture and checks `AudioContext` readiness during `session_open` / `ensure_connected()`.
- In headed mode, clicking anywhere in the Audio Studio window also unlocks `AudioContext` immediately.
- Offline rendering/export in Audio Studio uses `OfflineAudioContext` and works even when audio output hardware is muted or unavailable.

---

## 5. FFmpeg / ffprobe Not Found

**Symptom:** Audio QA (`audio_measure_loudness`, `audio_detect_silence`, `external_audio_process`) reports `FFMPEG_NOT_FOUND`.  
**Fix:**
- **Windows:** `winget install Gyan.FFmpeg` (the bridge automatically checks `%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*` even before restarting your terminal).
- **macOS:** `brew install ffmpeg`
- **Linux (Debian/Ubuntu):** `sudo apt-get install ffmpeg`
- Verify with `ffmpeg -version` and `ffprobe -version`.

---

## 6. `UPSTREAM_MODIFIED` Integrity Error

**Symptom:** Server refuses to start with `UPSTREAM_MODIFIED`.  
**Cause:** One or more tracked source files inside `<AUDIO_STUDIO_PATH>` differ from the pinned clean state, or untracked files were placed inside `src/audio-studio`.  
**Fix:**
- Inspect `git -C "<AUDIO_STUDIO_PATH>" status` to see what changed.
- Revert unintended changes in your Audio Studio repo, OR if you intentionally updated `HeyPuter/everything` to a newer upstream commit, follow [`docs/upstream-integrity-and-drift.md`](upstream-integrity-and-drift.md).

---

## 7. `UPSTREAM_UI_DRIFT_DETECTED`

**Symptom:** `ai-audiostudio check-drift` reports missing menu labels, selectors, or `window.as` commands.  
**Fix:**
- Verify you are on the pinned commit listed in `config/upstream_manifest.json`, or update adapters per [`CONTRIBUTING.md`](../CONTRIBUTING.md#4-updating-the-pinned-upstream-audio-studio-commit).

---

## 8. `LOCK_CONFLICT` Between Multiple Agents

**Symptom:** Second agent receives `LOCK_CONFLICT` with the active lock holder's `agent_id` and expiry timestamp.  
**Fix:**
- Read-only tools (`audio_inspect`, `audiostudio_get_active_document`, `session_status`) can run concurrently.
- Wait for the active agent to release the lock (`session_release_lock`) or expire its heartbeat lease, or use the coordinator job queue (`workflow_run_template`) to serialize multi-agent stages automatically.

---

## 9. Browser Tab Crash or Disconnect

**Symptom:** Chromium tab crashes mid-session (`BROWSER_CRASHED` / `BROWSER_NOT_CONNECTED`).  
**Fix:**
- All jobs and audit records persist in SQLite, and working copies/backups remain intact on disk.
- Call `session_recover` (or restart via `session_open`) to relaunch the isolated browser cleanly and reload from the latest checkpoint backup.
