# HeyPuter Audio Studio — Phase 1 Compatibility Report

> **Sanitization notice:** This report is sanitized for public GitHub distribution. All machine-specific absolute paths, drive letters, usernames, and local secrets are omitted; placeholders `<INSTALL_ROOT>` and `<AUDIO_STUDIO_PATH>` are used throughout. Local machine details are stored exclusively in gitignored `reports/audio_studio_environment.json` and `config/settings.yaml`.

---

## 1. Executive Summary

**Compatibility Gate Result: PASS (Headed & Opt-In Headless Round-Trip Verified)**

Unmodified local **HeyPuter Audio Studio v2.0.0** runs reliably on `http://127.0.0.1:5621/` in strict local-only offline mode (with external egress to `js.puter.com` and `plausible.io` blocked by default), renders cleanly in isolated **headed** Chromium (`160.0.8195.19`) with WebGL2, WebAssembly (`dsp.wasm`), and `AudioWorklet` active, and completes a full WAV open -> visible edit (`+6.0 dB` Amplify) -> WAV export -> independent FFmpeg/Python QA validation round-trip with **zero modifications** to upstream Audio Studio source code and **zero changes** to the original source WAV fixture.

### Critical Discovery Findings

1. **Upstream License Correction (`AGPL-3.0-only`):** Although early planning notes assumed MIT, `src/audio-studio/package.json` and `src/audio-studio/LICENSE` in the audited commit specify **`AGPL-3.0-only`** (with `@breezystack/lamejs` under `LGPL-3.0` and `lucide` under `ISC`). Because this MCP integration treats `<AUDIO_STUDIO_PATH>` as an external, strictly read-only runtime dependency with zero copied or modified source files, clean licensing separation is maintained.
2. **Sparse-Checkout Dependency (`dev/puter-localhost.mjs`):** `src/audio-studio/vite.config.js` imports `../../dev/puter-localhost.mjs`. Any optional sparse-checkout setup for new GitHub users must include both `src/audio-studio` and `dev/puter-localhost.mjs`.
3. **Dev-Mode Native Runtime (`window.as`) + Offline Degradation:** Unmodified `src/main.js` attaches the live `App` singleton to `window.as` when served via Vite dev mode (`import.meta.env.DEV === true`), exposing 596 commands, 30 panels, `effectsRack`, `multitrack`, `TrackControls`, and `engine`. When external egress is blocked (`window.puter === undefined`), `src/storage/puter.js` degrades gracefully to local `<input type="file">` and `downloadBlob()`.
4. **Menuitem Accessible-Name Contract:** Popup menu items render shortcut text inside `[role="menuitem"]` (e.g., `Open from This Device... Ctrl+Shift+O`). Cross-platform UI selectors must match `.menu-label` inside `[role="menu"] [role="menuitem"]`.
5. **Cross-Platform Integrity Manifest Line-Ending Policy:** Upstream tracked text blobs in Git `HEAD` use LF (`\n`), whereas Windows Git checkouts with `core.autocrlf=true` materialize CRLF (`\r\n`). `config/upstream_manifest.json` stores canonical Git `HEAD` SHA-256 digests (`703` tracked files across `src/audio-studio` and `dev/puter-localhost.mjs`), and integrity checks normalize CRLF -> LF for text files so hashes match identically across Windows, macOS, and Linux.

---

## 2. Host Platform & Prerequisites Audit

| Component | Requirement | Verified Version / Status | Result |
| --- | --- | --- | --- |
| Operating System | Windows 11 / macOS / Linux | Windows 11 (`NT 10.0.26300.0`) | Pass |
| Architecture | x64 / arm64 | `x64` (`amd64`) | Pass |
| Desktop Display (Headed Mode) | Active desktop display | Available (headed Chromium verified live) | Pass |
| Node.js | `>= 22.12` | `v26.13.1` (managed via `fnm`) | Pass |
| npm | Compatible with Node | `11.20.0` | Pass |
| Git | Required for upstream verification | `2.56.0.windows.2` | Pass |
| Python | `>= 3.12` (project-local `.venv`) | `3.12.16` (managed via `uv 0.13.14`) | Pass |
| Playwright / Chromium | Isolated Playwright Chromium | `playwright 1.66.0` / `Chromium 160.0.8195.19` (`chromium-1259`) | Pass |
| FFmpeg / ffprobe | External QA & inspection (optional) | `FFmpeg 9.1` / `ffprobe 9.1` | Pass |

---

## 3. Upstream Repository & Build Metadata (Read-Only)

| Field | Audited Value |
| --- | --- |
| Repository URL | `https://github.com/HeyPuter/everything.git` |
| Branch | `main` |
| Repository `HEAD` Commit SHA | `43369a73bcbddb8baad7ca29d68956a9280e1e7b` (2026-12-05) |
| Last `src/audio-studio` Commit SHA | `e750be36d39a38cf6b5d8329e269c383b36a5dd5` (2026-11-19) |
| Package Name & Version | `audio-studio` `2.0.0` (`"type": "module"`, `"private": true`) |
| Package License | `AGPL-3.0-only` |
| Node Engine Requirement | `>=22.12` |
| Runtime Dependencies | `@breezystack/lamejs@1.2.7` (`LGPL-3.0`), `lucide@1.54.0` (`ISC`) |
| Dev Dependencies | `vite@8.3.4`, `vitest@5.0.3`, `jsdom@30.1.2` |
| Built-in DSP WASM | `src/audio/dsp.wasm` (compiled from `wasm/dsp` Rust crate; committed in repo, no Rust toolchain required at runtime) |
| Vite Dev Server Binding | `host: '127.0.0.1'`, `port: 5621`, `strictPort: true`, `base: './'` |
| Vite Plugins | `puterLocalhost('audio-studio')` from `../../dev/puter-localhost.mjs` |
| HTTP Response Headers Observed | `Vary: Origin`, `Content-Type: text/html`, `Cache-Control: no-cache` (COOP/COEP **not** set and **not** required; no `SharedArrayBuffer` dependency) |
| Tracked Manifest Scope | `703` files (`src/audio-studio/**` + `dev/puter-localhost.mjs`) in `config/upstream_manifest.json` |

### Upstream Cleanliness Note

- During Phase 1, **zero** files inside `<AUDIO_STUDIO_PATH>` or its parent repository were created, modified, or deleted by this tool.
- On the audited local host, a **pre-existing** working-tree diff on `src/audio-studio/package-lock.json` (`3 insertions, 107 deletions`, consistent with a prior `npm install` under npm 11) was already present before Phase 1 began and was left strictly untouched in compliance with the zero-modification rule. All source files under `src/audio-studio/src/`, `public/`, `wasm/`, `vite.config.js`, `index.html`, and `package.json` were clean.

---

## 4. Live Surface & Browser Capabilities Audit

Observed live inside isolated Chromium `160.0.8195.19` served from `http://127.0.0.1:5621/`:

- **Local-only egress guard verified:**
  - Blocked external requests: `https://js.puter.com/v2/`, `https://plausible.io/js/pa-4xPTn6Ws6hJqP_vs-99Yy.js`
  - `window.puter` present: `false` (no cloud sign-in prompts, zero external network bytes sent)
- **Browser engine readiness:**
  - WebGL2: `true`
  - `AudioContext` + `AudioWorkletNode`: `true`
  - Initial `AudioContext.state` (with `--autoplay-policy=no-user-gesture-required`): `"running"`
  - Unexpected console errors: `0`
  - Uncaught `pageerror` exceptions: `0`
  - Unexpected modal/native dialogs: `0`
- **Discovered app surface:**
  - `window.as` present (Vite dev mode): `true`
  - Registered commands: **596** total (`81` `fx.*`, `148` `mt.*` / `clip.*`)
  - Docked panels: **30** (`amplitude`, `assistant`, `batch`, `diagnostics`, `editor`, `effects`, `events`, `favorites`, `files`, `frequency`, `history`, `learn`, `levels`, `loudness`, `markers`, `media`, `metadata`, `mixer`, `phase`, `phaseAnalysis`, `playlist`, `properties`, `selection`, `time`, `tools`, `trackPanner`, `tracks`, `transport`, `video`, `zoom`)
  - Top-level WAI-ARIA menus (`[role="menubar"]`): `File`, `Edit`, `Multitrack`, `Clip`, `Effects`, `Favorites`, `View`, `Window`, `Help`
  - Workspaces: `Default`, `Edit Audio to Video`, `Radio Production`
  - Command search input (`input[aria-label="Search commands"]`): present

---

## 5. Live Round-Trip Proof Results (Headed + Opt-In Headless)

### Test Procedure

1. Generated a deterministic stereo 16-bit PCM 48 kHz 440 Hz sine WAV fixture (`2.0 s`, `96,000` frames, target peak `-12.0 dBFS`) into `<INSTALL_ROOT>/temp/phase1_source.wav` and recorded its SHA-256 (`89e6e6ddcc52a8a51a2305feb1339f95d5e2dbdad71c52b14a5368ff874cab2f`).
2. Created a working copy (`<INSTALL_ROOT>/temp/phase1_working.wav`) so the original source fixture was never directly passed to the editor.
3. Loaded the working copy via unmodified `File > Open from This Device...` + Playwright file-chooser bridge into unmodified Audio Studio on `http://127.0.0.1:5621/`.
4. Verified in-app metadata read-back (`sampleRate: 48000`, `channelCount: 2`, `length: 96000`, `bitDepth: 16`, `dirty: false`, `historyLength: 1`).
5. Executed a visible audio edit inside Audio Studio: **Amplify `+6.0 dB`** (`fx.amplify`, `{ left: 6, right: 6, linked: true }`), confirming `ok: true`, `dirty: true`, `undoLabel: "Amplify"`, `historyLength: 2`.
6. Exported the edited audio via unmodified `File > Export > Download to This Device...` + Playwright download bridge to `<INSTALL_ROOT>/exports/`.
7. Independently decoded and measured both source and exported WAVs using **FFmpeg 9.1 / ffprobe 9.1** and **Python 3.12 `wave`/`struct`**.
8. Repeated the full round-trip in opt-in `--headless` mode for CI verification.

### Measured Validation Metrics

| Metric | Source Fixture | Exported WAV (Headed — Default) | Exported WAV (Headless — Opt-In CI) |
| --- | --- | --- | --- |
| Page Load Time | — | `1804.7 ms` | `1527.9 ms` |
| Decode Integrity (`ffprobe` / `ffmpeg`) | Pass (`pcm_s16le`) | Pass (`pcm_s16le`) | Pass (`pcm_s16le`) |
| Sample Rate / Channels / Bit Depth | `48000 Hz` / `2 ch` / `16-bit` | `48000 Hz` / `2 ch` / `16-bit` | `48000 Hz` / `2 ch` / `16-bit` |
| Duration (`frames`) | `2.0 s` (`96000`) | `2.0 s` (`96000`) | `2.0 s` (`96000`) |
| Python Peak (`dBFS`) | `-12.000 dBFS` | `-5.999 dBFS` | `-5.999 dBFS` |
| Python RMS (`dBFS`) | `-15.011 dBFS` | `-9.011 dBFS` | `-9.011 dBFS` |
| FFmpeg `volumedetect` Max / Mean | `-12.0 dB` / `-15.0 dB` | `-6.0 dB` / `-9.0 dB` | `-6.0 dB` / `-9.0 dB` |
| Measured Peak Delta | — | **`+6.0 dB`** (expected `+6.0 dB`) | **`+6.0 dB`** (expected `+6.0 dB`) |
| Export SHA-256 | `89e6e6dd...74cab2f` | `1d18e94b...12ea05d` | `1d18e94b...12ea05d` (bit-identical) |
| Unexpected Console / Page Errors | — | `0` / `0` | `0` / `0` |
| Source Fixture SHA-256 Unchanged | — | **Verified (`true`)** | **Verified (`true`)** |
| Upstream Source Modifications by Tool | — | **0 files** | **0 files** |

---

## 6. Gate Recommendation

All Phase 1 discovery, compatibility, zero-modification, local-only egress, and headed/headless round-trip criteria have **passed**. Proceed to **Phase 2** upon user approval of this report, [docs/audio-studio-capability-matrix.md](../docs/audio-studio-capability-matrix.md), and [docs/adr-001-integration-route.md](../docs/adr-001-integration-route.md).
