# HeyPuter Audio Studio — Audited Capability Matrix

**Audited upstream repository:** `https://github.com/HeyPuter/everything.git` (`main`)  
**Pinned repo commit SHA:** `43369a73bcbddb8baad7ca29d68956a9280e1e7b`  
**Last Audio Studio commit SHA:** `e750be36d39a38cf6b5d8329e269c383b36a5dd5`  
**Audited Audio Studio version:** `2.0.0` (`AGPL-3.0-only`)  
**Machine-readable source of truth:** [config/audio_studio_capabilities.json](../config/audio_studio_capabilities.json)  
**Audit date:** 2026-12-12  

---

## 1. Audited Runtime & Control Surfaces

Read-only inspection of `src/audio-studio` and live headed Chromium verification (`Chromium 160.0.8195.19` against unmodified Vite dev server on `http://127.0.0.1:5621/`) confirmed three strictly non-invasive control surfaces:

1. **Dev-Mode Application Runtime (`audio_studio_native_api`):**
   - In Vite development mode (`import.meta.env.DEV === true`, `npm run dev` on `127.0.0.1:5621`), unmodified `src/main.js` explicitly attaches the live `App` singleton to `window.as`.
   - `window.as` exposes:
     - `window.as.commands` (`CommandRegistry`): **596** registered commands (`81` `fx.*`, `148` `mt.*`/`clip.*`, plus file, edit, marker, view, transport, and window commands) with `.run(id, args)`, `.isEnabled(id, args)`, `.isChecked(id, args)`, and `.label(id)`.
     - `window.as.documents`, `window.as.active` (`AudioFile` or `Session`), `window.as.activate(doc)`, `window.as.closeDocument(doc, { force })`.
     - `window.as.engine` (`AudioWorklet` mixer, `state`, `playhead`, `ctx`, `meters`).
     - `window.as.effectsRack` (`get(doc)`, `set(rack, doc)`), `window.as.addToRack(id, values)`, `window.as.applyRack()`.
     - `window.as.multitrack` (`insertDocs`, `insertFiles`, `recorder`) and `session.controls` (`TrackControls.set`, `TrackControls.toggle`).
   - **Important constraint:** `window.as` is **not** attached in production `vite preview` builds (`import.meta.env.DEV === false`). Our managed local supervisor therefore runs Vite dev server (`127.0.0.1:5621`) by default so the typed allowlisted bridge can use `audio_studio_native_api`, with semantic UI automation (`audio_studio_ui_automation`) as the fallback/file-bridge layer.
   - **Security rule:** MCP clients **never** send arbitrary JS or command strings. Every MCP tool invokes only a pre-reviewed, typed, allowlisted adapter operation.

2. **Built-in JavaScript Automation Dialog (`File > Browse and Run Script...`, `file.runScript`):**
   - Unmodified `src/commands/scripts.js` provides an interactive scripting dialog exposing `app`, `run(id, args)`, `effect(id, values)`, `effects()`, `exportFile(doc, opts)`, `files.open(blobs)`, `seconds(n)`, `marker(at, opts)`, `log(...)`, and `wait(ms)`.
   - This confirms Audio Studio's own documented automation idioms (`doc.setSelection`, `run('fx.fadeIn')`, `run('fx.normalizePeak', { peak })`, `effect('amplify', { left, right })`, `exportFile`, `marker`). We **never** expose raw script execution to MCP clients.

3. **Semantic DOM / ARIA & Playwright File Bridge (`audio_studio_ui_automation`):**
   - WAI-ARIA menubar (`[role="menubar"]`), popup menus (`[role="menu"] [role="menuitem"]`), mode radiogroup (`[role="radiogroup"][aria-label="Editor"]`), toolbar (`[role="toolbar"][aria-label="Main toolbar"]`), workspace tabs (`[role="tablist"][aria-label="Workspaces"]`), command search (`input[aria-label="Search commands"]`), modal dialogs (`[role="dialog"][aria-modal="true"]`), and floating effect windows (`[role="dialog"][aria-modal="false"]`).
   - **Verified live DOM detail:** Popup menu items include shortcut text inside the `[role="menuitem"]` accessible name (e.g., `Open from This Device... Ctrl+Shift+O` on Windows/Linux vs. `⇧⌘O` on macOS). Selectors **must** match `.menu-label` inside `[role="menu"] [role="menuitem"]` for OS-independent reliability.
   - **Offline / Puter degradation verified:** `src/storage/puter.js` degrades cleanly when `https://js.puter.com/v2/` is blocked by our local-only egress guard (`window.puter === undefined`). All file-open flows fall back to `<input type="file">` (bridged via Playwright `expect_file_chooser().set_files()`), and all exports/session saves fall back to `downloadBlob()` (bridged via Playwright `expect_download()`).

---

## 2. Verified Export Formats (`src/export/formats.js`)

| Format ID | Label | Lossy | Bit Depths / Settings | WebCodecs Required | Live Tested | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| `wav` | Wave PCM (`*.wav`) | No | 8, 16, 24, 32-bit float / 32-bit int; up to 65,535 ch | No | Yes (headed + headless) | Preserves BWF/iXML/RIFF/Cart/XMP & markers |
| `aiff` | AIFF (`*.aif`, `*.aiff`) | No | 8, 16, 24, 32-bit float / 32-bit int | No | Planned (Phase 5/6) | Built-in encoder |
| `flac` | FLAC (`*.flac`) | No | 8, 16, 24-bit; level 0–8; up to 8 ch | No | Planned (Phase 5/6) | Rust WASM encoder (`dsp.wasm`) |
| `mp3` | MP3 Audio (`*.mp3`) | Yes | CBR bitrates (default 192 kbps); max 2 ch | No | Planned (Phase 5/6) | `@breezystack/lamejs` (CBR only; no VBR) |
| `opus` | Ogg Opus (`*.opus`) | Yes | 48 kHz only; 32–256 kbps; max 2 ch | **Yes** | Planned (Phase 5/6) | Ogg **Opus** only; **Ogg Vorbis is NOT supported** |
| `m4a` | AAC in MPEG-4 (`*.m4a`) | Yes | 44.1 / 48 kHz; 96–192 kbps; max 2 ch | **Yes** | Planned (Phase 5/6) | Dependent on browser WebCodecs AAC support |

---

## 3. Verified Effects Catalog (`EFFECT_GROUPS` + One-Step Commands)

Audio Studio v2.0.0 ships **64** grouped effects across 10 categories (compiled in Rust WebAssembly `src/audio/dsp.wasm` + offline workers), plus **10** one-step effect commands (`fx.invert`, `fx.reverse`, `fx.silence`, `fx.dcOffset`, `fx.fadeIn`, `fx.fadeOut`, `fx.normalizePeak`, `fx.toMono`, `fx.toStereo`, `fx.matchLoudness`) and **4** generators (`gen.noise`, `gen.speech`, `gen.tones`, `gen.silence`) — totaling **81 `fx.*` commands** observed live:

- **Amplitude and Compression (13):** `amplify`, `channelMixer`, `deesser`, `dynamics`, `dynamicsProcessing`, `fadeEnvelope`, `gainEnvelope`, `hardLimiter`, `multibandCompressor`, `normalize`, `singleBandCompressor`, `speechVolumeLeveler`, `tubeCompressor`
- **Delay and Echo (3):** `analogDelay`, `delay`, `echo`
- **Diagnostics (4):** `declicker`, `declipper`, `deleteSilence`, `markAudio`
- **Filter and EQ (7):** `fftFilter`, `graphicEq10`, `graphicEq20`, `graphicEq30`, `notchFilter`, `parametricEq`, `scientificFilter`
- **Modulation (4):** `chorus`, `chorusFlanger`, `flanger`, `phaser`
- **Noise Reduction / Restoration (13):** `captureNoisePrint`, `noiseReduction`, `learnSoundModel`, `soundRemover`, `clickPopEliminator`, `hissReduction`, `adaptiveNoiseReduction`, `autoClickRemover`, `autoHeal`, `autoPhaseCorrection`, `dehummer`, `denoise`, `dereverb`
- **Reverb (5):** `convolutionReverb`, `fullReverb`, `reverb`, `studioReverb`, `surroundReverb`
- **Special (7):** `distortion`, `dopplerShifter`, `guitarSuite`, `loudnessMaximizer`, `mastering`, `loudnessMeter`, `vocalEnhancer`
- **Stereo Imagery (3):** `centerChannelExtractor`, `graphicPhaseShifter`, `stereoExpander`
- **Time and Pitch (5):** `automaticPitchCorrection`, `manualPitchCorrection`, `pitchBender`, `pitchShifter`, `stretchPitch`

---

## 4. Operation-by-Operation Capability Matrix

### 4.1 Application, Live Browser Session & Diagnostics

| MCP Tool | Route | Scope | Sync/Async | Verified Contract | Post-Action Verification | Live Tested |
| --- | --- | --- | --- | --- | --- | --- |
| `audiostudio_get_status` | `audio_studio_native_api` (fallback: `audio_studio_ui_automation`) | Both | Sync | `window.as` + `[role="menubar"]` + `document.title` | Menubar visible, no blocking dialog, 0 page errors | Yes |
| `audiostudio_get_version_info` | `audio_studio_native_api` | Both | Sync | Server metadata + `upstream_manifest.json` + Chromium/Node versions | Matches pinned commit SHA | Yes |
| `audiostudio_get_capabilities` | `audio_studio_native_api` | Both | Sync | `config/audio_studio_capabilities.json` + live registry check | Schema validated | Yes |
| `audiostudio_launch` | `audio_studio_ui_automation` | Both | Async | Local Vite (`127.0.0.1:5621`) + headed Chromium + egress guard | HTTP 200, menubar visible, `window.puter` absent | Yes |
| `audiostudio_attach_browser` | `audio_studio_ui_automation` | Both | Async | Playwright `connect_over_cdp` on `127.0.0.1` only | Audio Studio page attached | Phase 4 |
| `audiostudio_disconnect` | `audio_studio_ui_automation` | Both | Async | Close Playwright context; optionally stop local server | Context closed, lock released | Yes |
| `audiostudio_set_browser_mode` | `audio_studio_ui_automation` | Both | Async | Switch `headed` (default) ↔ `headless` (opt-in) while idle | Both modes verified live | Yes |
| `audiostudio_set_live_pacing` | `audio_studio_ui_automation` | Both | Sync | Bridge inter-step pacing delay (ms) | Stored in session config | Phase 4 |
| `audiostudio_pause_for_user` / `resume_after_user` | `audio_studio_ui_automation` | Both | Sync | Coordinator `waiting_for_user` state handoff | Blocks writes while paused; re-syncs DOM on resume | Phase 4 |
| `audiostudio_get_active_document` | `audio_studio_native_api` | Both | Sync | `window.as.active` fields + `document.title` | Exact sampleRate/channels/length/dirty read-back | Yes |
| `audiostudio_get_editor_mode` | `audio_studio_native_api` | Both | Sync | `window.as.active?.kind` + `[role="radiogroup"][aria-label="Editor"]` | `audio` (waveform) vs `session` (multitrack) | Yes |
| `audiostudio_get_playback_state` | `audio_studio_native_api` | Both | Sync | `window.as.engine.state`, `window.as.playhead`, `ctx.state` | Matches engine state | Yes |
| `audiostudio_get_recent_errors` | `audio_studio_ui_automation` | Both | Sync | Console/pageerror/blocked-egress ring buffer | Separates blocked egress from app errors | Yes |
| `audiostudio_run_diagnostics` | `audio_studio_native_api` | Both | Async | Integrity + loopback + Chromium + WebGL2 + AudioWorklet + egress | Structured pass/warn/fail | Yes |
| `audiostudio_verify_upstream_integrity` | `external_audio_engine` | Both | Sync | `git status --porcelain` + LF-normalized SHA-256 manifest check | Detects any modified/untracked file | Yes |

### 4.2 Files, Workspace & Projects

| MCP Tool | Route | Scope | Sync/Async | Verified Contract | Post-Action Verification | Live Tested |
| --- | --- | --- | --- | --- | --- | --- |
| `audio_inspect_file` | `external_audio_engine` | Both | Async | `ffprobe` + Python audio inspection | Codec, rate, ch, duration, peak, RMS, SHA-256 | Yes |
| `audio_list_workspace_files` | `external_audio_engine` | Both | Sync | Workspace-bounded `pathlib` listing | Rejects traversal outside `<INSTALL_ROOT>` | Phase 2 |
| `audiostudio_open_audio` | `audio_studio_ui_automation` | Waveform | Async | Working copy -> `File > Open from This Device...` + `expect_file_chooser()` | `active.length > 0`, source SHA-256 unchanged | Yes |
| `audiostudio_open_project` | `audio_studio_ui_automation` | Multitrack | Async | `File > Open from This Device...` with `.zip` archive (or `.asesx` + media) | `active.kind === 'session'` | Phase 5 |
| `audiostudio_create_project` | `audio_studio_ui_automation` | Multitrack | Async | `file.newSession` dialog (name, template, rate, bitDepth, mix) | `active.kind === 'session'` | Phase 5 |
| `audiostudio_save_project` / `save_project_as` | `audio_studio_ui_automation` | Multitrack | Async | Offline `file.save` / `file.saveAs` downloads `.zip` session archive -> atomic save to `projects/` | Valid `.zip` containing `.asesx`, `doc.dirty === false` | Phase 5 |
| `audiostudio_close_document` | `audio_studio_native_api` | Both | Async | `window.as.closeDocument(doc, { force })` (confirmation if dirty) | Removed from `window.as.documents` | Phase 5 |
| `audiostudio_get_project_info` | `audio_studio_native_api` | Both | Sync | Read `window.as.documents` & active AudioFile/Session properties | Schema validated | Yes |
| `audiostudio_create_backup` | `external_audio_engine` | Both | Async | Timestamped copy into `<INSTALL_ROOT>/backups/` + SQLite hash record | Backup file & SHA-256 verified | Phase 5 |
| `audiostudio_get_metadata` | `audio_studio_native_api` | Waveform | Sync | Read `window.as.active.state.meta` (BWF/iXML/ID3/RIFF/Cart/XMP) | Returns tag map | Phase 5 |
| `audiostudio_set_metadata` | `audio_studio_ui_automation` | Waveform | Async | `window.metadata` panel tabs -> edit inputs -> commit | `active.state.meta` updated, undoable | Phase 5 |

### 4.3 Waveform Editing

| MCP Tool | Route | Sync/Async | Verified Contract | Post-Action Verification | Live Tested |
| --- | --- | --- | --- | --- | --- |
| `waveform_get_selection` / `set_selection` | `audio_studio_native_api` | Sync | `active.selection` / `active.setSelection(start, end, { channels })` | Read back clamped frame range | Phase 5 |
| `waveform_select_all` | `audio_studio_native_api` | Async | `commands.run('edit.selectAll')` / `Mod+A` | `selection == [0, length]` | Phase 5 |
| `waveform_cut` / `copy` / `paste` / `delete_selection` | `audio_studio_native_api` | Async | `edit.cut`, `edit.copy`, `edit.paste`, `edit.delete` | `undoLabel` + `doc.length` / clipboard check | Phase 5 |
| `waveform_trim` | `audio_studio_native_api` | Async | `commands.run('edit.crop')` / `Mod+T` | `doc.length === selectionLength`, `undoLabel === 'Crop'` | Phase 5 |
| `waveform_split` | **`unsupported`** | Sync | Not a native Waveform command (splitting is a Multitrack clip op: `clip.split`) | Returns `UNSUPPORTED_OPERATION` with alternatives (`multitrack_split_clip`, `waveform_trim`, `edit.copyToNew`) | Audited |
| `waveform_join` | `audio_studio_ui_automation` | Async | `File > Open Append > To Current...` (`file.appendCurrent`) + file chooser | `doc.length` increased, `undoLabel === 'Append'` | Phase 5 |
| `waveform_insert_silence` | `audio_studio_native_api` | Async | `commands.run('edit.insertSilence', { seconds })` | `doc.length` increased, `undoLabel === 'Insert Silence'` | Phase 5 |
| `waveform_adjust_gain` | `audio_studio_native_api` | Async | `commands.run('fx.amplify', { values: { left, right, linked: true } })` | `ok === true`, `undoLabel === 'Amplify'`; **verified +6.0 dB export delta** | **Yes** |
| `waveform_fade_in` / `fade_out` | `audio_studio_native_api` | Async | `commands.run('fx.fadeIn' / 'fx.fadeOut', { curve })` | `undoLabel === 'Fade In' / 'Fade Out'` | Phase 5 |
| `waveform_reverse` | `audio_studio_native_api` | Async | `commands.run('fx.reverse')` | `undoLabel === 'Reverse'` | Phase 5 |
| `waveform_change_tempo` | `audio_studio_native_api` | Async | `commands.run('fx.stretchPitch', { values })` | `undoLabel === 'Stretch and Pitch'`, length scaled | Phase 5 |
| `waveform_change_pitch` | `audio_studio_native_api` | Async | `commands.run('fx.pitchShifter', { values })` | `undoLabel === 'Pitch Shifter'` | Phase 5 |
| `waveform_undo` / `redo` | `audio_studio_native_api` | Async | `commands.run('edit.undo' / 'edit.redo')` | `history.index` decremented/incremented | Phase 5 |

### 4.4 Multitrack Editing

| MCP Tool | Route | Sync/Async | Verified Contract | Post-Action Verification |
| --- | --- | --- | --- | --- |
| `multitrack_get_session` / `get_tracks` / `get_clips` / `get_timeline` | `audio_studio_native_api` | Sync | Read `window.as.active` (`kind === 'session'`) & `state.tracks` / `state.clips` / `state.markers` | Schema validated |
| `multitrack_create_track` / `delete_track` / `rename_track` | `audio_studio_native_api` | Async | `mt.addTracks` (accepts `{ audio, bus }` args without dialog), `mt.deleteTrack`, `mt.renameTrack` | Track list updated |
| `multitrack_set_track_volume` / `pan` / `mute` / `solo` | `audio_studio_native_api` | Sync | `session.controls.set(id, 'volume'|'pan', val, 'change')`, `session.controls.toggle(id, 'mute'|'solo', bool)` | Undoable step & track field verified |
| `multitrack_set_track_output` | `audio_studio_native_api` | Async | `commands.run('mt.setTrackOutput', { id, output })` | Routing cycle-checked & read back |
| `multitrack_add_clip` | `audio_studio_ui_automation` | Async | `mt.insertFiles` (file chooser) or `window.as.multitrack.insertDocs(session, docs, { at })` | Clip created on track |
| `multitrack_move_clip` | `audio_studio_native_api` | Async | Clip selection + nudge commands or verified session timeline placement | Clip `start` & `trackId` verified |
| `multitrack_trim_clip` | `audio_studio_native_api` | Async | `selectClips` + `setSelection` + `clip.trimToSelection` (or `trimInToPlayhead`/`trimOutToPlayhead`) | Clip `start`/`length` updated |
| `multitrack_split_clip` / `delete_clip` | `audio_studio_native_api` | Async | `selectClips` + `setCursor` + `clip.split` / `edit.delete` | Clip array updated |
| `multitrack_set_clip_gain` | `audio_studio_ui_automation` | Async | `selectClips` + `clip.gain` dialog (`input[aria-label='Clip gain in dB']`) | Clip `gain` verified (-48..+24 dB) |
| `multitrack_set_clip_fades` | `audio_studio_native_api` | Async | `clip.fadeIn*` / `clip.fadeOut*` commands (+ Properties panel for custom fade length) | Clip `fadeIn`/`fadeOut` verified |
| `multitrack_set_automation` | `audio_studio_native_api` | Async | `mt.setAutomationMode`, `mt.setAutomationParam`, `mt.toggleKeyframe`, `mt.clearAutomation`, `session.controls.set` | Automation lane points verified |
| `multitrack_render_mix` | `audio_studio_native_api` | Async | `mt.mixdownAll` / `mt.mixdownTime` / `mt.mixdownClips` (or `export.mixdownSession`) | Rendered `AudioFile` or exported mixdown verified |
| `multitrack_export_stems` | `audio_studio_ui_automation` | Async | `export.mixdownSession` -> `Change mixdown options` -> select tracks/buses & Master -> `Export` + `expect_download()` | Each downloaded stem validated by FFmpeg/Python |

### 4.5 Effects, Restoration, Mixing, Mastering, Transport, Markers, Export & QA

| Group | Tools | Verified Route | Notes / Edge Cases |
| --- | --- | --- | --- |
| **Effects & Rack** | `effects_list_available`, `effects_get_parameters`, `effects_apply`, `effects_remove`, `effects_reorder`, `effects_set_parameter`, `effects_load_preset`, `effects_save_preset`, `effects_get_rack_state` | `audio_studio_native_api` (rack presets via `audio_studio_ui_automation`) | `effects_apply` verified live (`fx.amplify`). Rack has 16 realtime slots (`window.as.effectsRack`). |
| **Restoration** | `restoration_noise_reduction`, `restoration_de_reverb`, `restoration_de_click`, `restoration_de_ess` | `audio_studio_native_api` | All 4 exist natively (`fx.denoise` / `fx.adaptiveNoiseReduction` / `fx.captureNoisePrint` + `fx.noiseReduction`, `fx.dereverb`, `fx.autoClickRemover` / `fx.clickPopEliminator` / `fx.declicker`, `fx.deesser`). Note: `fx.noiseReduction` requires a captured noise print first; `fx.denoise` does not. |
| **Mixing & Mastering** | `mix_set_track_levels`, `mix_set_pan`, `mix_apply_bus_processing`, `master_apply_chain`, `master_render` (Audio Studio); `mix_analyze_levels`, `master_analyze_loudness`, `master_measure_peak`, `master_measure_true_peak`, `master_validate_target` (`external_audio_engine`) | Mixed (strictly labeled) | Loudness/true-peak validation always uses explicit user/delivery targets and declares `execution_route` + measurement method. |
| **Transport** | `transport_play`, `transport_stop`, `transport_pause`, `transport_seek`, `transport_get_position` | `audio_studio_native_api` | Chromium launched with `--autoplay-policy=no-user-gesture-required`; `AudioContext` confirmed `"running"`. |
| **Markers** | `markers_list`, `markers_add`, `markers_update`, `markers_delete`, `markers_export` | `audio_studio_native_api` (`update` & `export` via `audio_studio_ui_automation`) | Supports cue, range, subclip, and cart markers; CSV/TSV export via `file.exportMarkers`. |
| **Export** | `export_audio`, `export_wav`, `export_mp3`, `export_flac`, `export_ogg`, `export_stems`, `export_get_presets` | `audio_studio_ui_automation` | `export_wav` live-verified in headed + headless Chromium. `export_ogg` maps to **Ogg Opus** (`*.opus`, WebCodecs); Ogg Vorbis returns `UNSUPPORTED_OPERATION`. |
| **QA & Workflows** | `qa_*`, `workflow_*`, `external_audio_process` | `external_audio_engine` / Coordinator | Independent FFmpeg 9.1 + Python validation; `external_audio_process` strictly opt-in and never substituted silently for Audio Studio edits. |

---

## 5. Known Constraints & Edge Cases

1. **Dev mode vs. Production preview:** `window.as` is exposed ONLY when serving Audio Studio via Vite dev server (`import.meta.env.DEV === true`). In `vite preview`, `window.as` is absent; operations requiring `window.as` would require fallback to pure UI automation. Therefore, our local supervisor defaults to Vite dev mode on `127.0.0.1:5621`.
2. **Sparse-checkout dependency:** `src/audio-studio/vite.config.js` imports `../../dev/puter-localhost.mjs`. Future GitHub users opting into sparse-checkout must pull both `src/audio-studio` and `dev/puter-localhost.mjs`.
3. **Ogg Vorbis & VBR MP3 absent:** Audio Studio explicitly does not ship a Vorbis or VBR MP3 encoder (`src/export/dialog.js` line 61); MP3 is CBR-only and Ogg export is Ogg Opus via WebCodecs.
4. **No native Waveform split:** Splitting audio into regions is a Multitrack clip operation (`clip.split`); in Waveform mode, `waveform_split` must return `UNSUPPORTED_OPERATION` and recommend `multitrack_split_clip`, `waveform_trim`, or range markers.
5. **Browser memory & local session persistence:** Offline multitrack sessions persist locally as `.zip` archives (`prepareSessionZip` + `downloadBlob`) rather than direct filesystem writes; the MCP File Manager captures the download atomically into `<INSTALL_ROOT>/projects/` and creates checkpoints in `<INSTALL_ROOT>/backups/`.
6. **License boundary:** Audio Studio (`src/audio-studio`) is licensed `AGPL-3.0-only` (with `@breezystack/lamejs` `LGPL-3.0` and `lucide` `ISC`). This MCP repository never copies, vendors, or modifies any Audio Studio files.
