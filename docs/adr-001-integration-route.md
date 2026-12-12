# ADR-001: Non-Invasive Integration Route for HeyPuter Audio Studio

- **Status:** Proposed (Pending Phase 1 User Approval)
- **Date:** 2026-12-12
- **Pinned Upstream Commit:** `43369a73bcbddb8baad7ca29d68956a9280e1e7b` (`src/audio-studio` last commit `e750be36d39a38cf6b5d8329e269c383b36a5dd5`)
- **Upstream Application:** HeyPuter Audio Studio `v2.0.0` (`AGPL-3.0-only`)

---

## 1. Context

We need a cross-platform (Windows, macOS, Linux), GitHub-publishable, multi-agent MCP server that lets AI agents control **HeyPuter Audio Studio** locally while honoring five strict constraints:

1. **Zero modifications to upstream Audio Studio source code** (`HeyPuter/everything/src/audio-studio` remains strictly read-only).
2. **Local-only execution** on `127.0.0.1` with external browser egress blocked by default (no Puter cloud sign-in, no external analytics).
3. **Live visible editing by default** in headed Chromium so users can watch every agent action and pause/intervene safely.
4. **Zero arbitrary code or shell execution** exposed to MCP clients.
5. **Honest provenance** separating edits performed inside Audio Studio from external FFmpeg/Python QA or explicitly requested external processing.

Phase 1 read-only source inspection and live Chromium testing revealed:

- Audio Studio v2.0.0 degrades cleanly offline when `https://js.puter.com/v2/` and `https://plausible.io/...` are blocked (`src/storage/puter.js`), falling back automatically to local `<input type="file">` and browser `downloadBlob()` flows.
- Audio Studio does **not** require COOP/COEP headers (`SharedArrayBuffer` is not used); `dsp.wasm`, WebGL2, Web Workers, and `AudioWorklet` all work cleanly over plain `http://127.0.0.1:5621/`.
- In Vite dev mode (`import.meta.env.DEV === true`), unmodified `src/main.js` attaches the live `App` singleton to `window.as`, exposing the 596-command `CommandRegistry`, active `AudioFile`/`Session` models, `effectsRack`, `multitrack` helpers, `TrackControls`, and `engine` state.
- In both dev and preview modes, Audio Studio renders a clean WAI-ARIA UI (`[role="menubar"]`, `[role="menu"]`, `[role="dialog"]`, `[role="radiogroup"]`, `[role="status"]`) and supports Playwright file-chooser upload injection and download capture.
- Audio Studio's `vite.config.js` imports `../../dev/puter-localhost.mjs` and binds to `127.0.0.1:5621` (`strictPort: true`).
- Audio Studio (`src/audio-studio`) is licensed **`AGPL-3.0-only`** (not MIT). Keeping our integration strictly external and non-invasive preserves clean licensing boundaries.

---

## 2. Decision

### 2.1 Primary Integration Route (Hybrid Tier 1 + Tier 2)

We adopt a **two-tier non-invasive browser bridge** backed by Playwright over an isolated Chromium context:

1. **Tier 1 — Allowlisted App-Native Runtime (`audio_studio_native_api`, primary for edits, state read-back, effects, transport, markers, and multitrack model operations):**
   - Run unmodified Audio Studio via its own Vite dev server (`node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5621 --strictPort`) so `window.as` is natively exposed by unmodified `src/main.js`.
   - Every MCP tool dispatches to a **pre-reviewed, typed, allowlisted Python/JS adapter handler** (e.g., `window.as.commands.run('fx.amplify', { values: ... })`, `window.as.active.setSelection(...)`, `session.controls.set(...)`).
   - **Never** expose `page.evaluate`, `file.runScript`, arbitrary JS strings, or raw shell execution to MCP clients. Every command ID, effect ID, and parameter value is validated against strict Pydantic schemas and the allowlisted capability matrix (`config/audio_studio_capabilities.json`).

2. **Tier 2 — Semantic DOM / ARIA & Playwright File Bridge (`audio_studio_ui_automation`, primary for local file I/O, dialogs, presets, and visual fallback):**
   - **File Ingest:** Copy source audio to a working path (protecting original recordings), open `File > Open from This Device...` via WAI-ARIA menubar + `.menu-label` matching inside `[role="menu"] [role="menuitem"]`, and inject the working file via Playwright `expect_file_chooser().set_files()`.
   - **Export & Project Save:** Drive `File > Export > Download to This Device...` / `File > Export > File...` / `export.mixdownSession` / offline `file.save` (ZIP archive), capturing downloads atomically via Playwright `expect_download()` into a staging directory before moving to `<INSTALL_ROOT>/exports/` or `<INSTALL_ROOT>/projects/`.
   - **Dialogs & Panels:** Use stable ARIA attributes (`[role="dialog"]`, `aria-label`, `.menu-label`) rather than brittle CSS chains or pixel coordinates, verified by automated UI drift tests (`check-drift`).

3. **Tier 3 — Read-Only Telemetry Observer (lightweight Playwright event listeners):**
   - Attach Playwright `console`, `pageerror`, `dialog`, and `route` listeners to capture app warnings/errors, detect unexpected modals (`UNEXPECTED_MODAL_DIALOG`), detect browser crashes (`PAGE_CRASHED`), and enforce the local-only egress lock. No `addInitScript` monkey-patching of Audio Studio internals is required or used.

### 2.2 Browser Lifecycle & Isolation Mode

- **Local Process Supervisor:** Launches unmodified Vite bound strictly to `127.0.0.1` (default port `5621`, configurable) from the user's configured `<AUDIO_STUDIO_PATH>`, or attaches to an already-running local `127.0.0.1` instance after verifying upstream source integrity.
- **Headed Chromium by Default:** Launches Playwright Chromium in **headed** mode (`headless=False`) using a dedicated persistent profile under `<INSTALL_ROOT>/browser-profile` (never the user's personal browser profile), with `--autoplay-policy=no-user-gesture-required` so `AudioContext` initializes directly into `"running"`.
- **Opt-In Headless & Local CDP:** Supports `--headless` exclusively as an explicit opt-in (e.g., CI/automated tests; verified working in Phase 1) and optional local `127.0.0.1` CDP attach to a dedicated managed Chromium instance (CDP port is never exposed outside loopback).
- **Strict Local-Only Egress Guard:** Context-level `context.route("**/*", ...)` allows only loopback (`127.0.0.1`, `localhost`, `audio-studio.puter.localhost`) plus `blob:`/`data:`/`about:` and aborts all external requests (`js.puter.com`, `plausible.io`, etc.) with `blockedbyclient`.
- **Human-in-the-Loop Safety:** Coordinator enforces a single exclusive write lock per session (`session_id = "default"`), supports configurable live pacing, supports `audiostudio_pause_for_user` / `audiostudio_resume_after_user` (`waiting_for_user`), and halts safely if an unexpected modal dialog appears.

### 2.3 External Audio Engine Boundary (`external_audio_engine`)

- **FFmpeg / ffprobe + Python audio analysis** are used strictly for:
  1. Read-only file inspection (`audio_inspect_file`),
  2. Independent post-export QA validation (decode integrity, sample rate, channels, duration, peak, true peak, clipping, integrated LUFS via `ebur128`, silence detection, phase),
  3. Explicitly requested `external_audio_process` operations (permission-gated under `external_processing`).
- External processing is **never** silently substituted for an Audio Studio operation. Every response carries an explicit `execution_route` provenance field.

---

## 3. Documented Gaps & Limitations

| Gap / Constraint | Classification | Behavior / Mitigation |
| --- | --- | --- |
| `waveform_split` (splitting a Waveform file into separate segments in-place) | `unsupported` (absent in Audio Studio Waveform mode) | Return `UNSUPPORTED_OPERATION` with honest alternatives: `multitrack_split_clip` (`clip.split`), `waveform_trim` (`edit.crop`), or Range Markers export. |
| Ogg Vorbis & VBR MP3 export | `unsupported` (Audio Studio has no Vorbis or VBR MP3 encoder) | `export_ogg` maps to Ogg Opus (`*.opus`) when WebCodecs Opus is available; requesting Ogg Vorbis or VBR MP3 returns `UNSUPPORTED_OPERATION` cleanly. |
| Production `vite preview` lacks `window.as` | Architectural constraint of unmodified `src/main.js` | Supervisor runs Vite dev mode on `127.0.0.1` by default. If a user explicitly points to a `vite preview` server, operations requiring `window.as` report `UNSUPPORTED_OPERATION` or use verified UI-only fallback where available. |
| Direct local disk save without browser download | Browser sandbox constraint (`puter.js` blocked offline) | Local file I/O is bridged cleanly via Playwright `expect_file_chooser()` and `expect_download()` with atomic staging, working copies, and SHA-256 verification. |
| Upstream `vite.config.js` depends on `../../dev/puter-localhost.mjs` | Upstream repo structure | Optional sparse-checkout flow for new GitHub users must check out both `src/audio-studio` and `dev/puter-localhost.mjs`. |

---

## 4. Consequences

- **Zero upstream edits:** `src/audio-studio` stays 100% unmodified and clean-room separated from our MIT-licensed MCP repository (critical given upstream's `AGPL-3.0-only` license).
- **High reliability & speed:** Allowlisted `window.as.commands.run(...)` calls eliminate fragile canvas/pixel-coordinate clicking while still updating the live headed Chromium UI in real time so the user watches every edit happen visibly.
- **Drift resilience:** Both the `window.as` command IDs/shapes and the WAI-ARIA DOM contracts (`[role="menubar"]`, `.menu-label`, `[role="dialog"]`) are version-pinned to commit `43369a73bcbddb8baad7ca29d68956a9280e1e7b` and verified by automated drift tests (`check-drift`).
