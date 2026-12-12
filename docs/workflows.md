# Multi-Agent Workflows & Human-in-the-Loop Guide

HeyPuter Audio Studio Multi-Agent MCP supports single-agent editing, coordinated multi-agent pipelines, and live human-in-the-loop collaboration inside the visible Chromium window.

---

## 1. Multi-Agent Coordination Model

When multiple agents (e.g., an **Intake/QA Agent**, an **Editing/Restoration Agent**, and a **Mastering/Export Agent**) work on the same Audio Studio session:

1. **Read-Only Concurrency:** Any agent may inspect audio files (`audio_inspect`, `audio_measure_loudness`, `audio_detect_silence`), query active document state (`audiostudio_get_active_document`), or read MCP resources (`audiostudio://session/status`, `audiostudio://capabilities/matrix`) simultaneously.
2. **Exclusive Write Lock:** Any mutating operation (`waveform_*`, `effect_*`, `multitrack_*`, `project_export_audio`) acquires the per-session exclusive write lock (`SessionLockManager`) with heartbeat renewal. Competing writers receive a structured `LOCK_CONFLICT` error with the holder's `agent_id` and lease expiration.
3. **Structured Handoff Manifests:** Each completed stage records a JSON handoff manifest containing `source_sha256`, `working_copy_path`, `output_sha256`, backup checkpoint ID, and independent QA metrics so downstream agents never guess what changed.
4. **Source File Protection:** Every `project_open_audio` call creates a managed working copy in `projects/` and a timestamped backup in `backups/`, guaranteeing the original recording's SHA-256 never changes.

---

## 2. Built-In Workflow Templates

Use `workflow_list_templates` and `workflow_run_template` (or MCP Prompts) to run structured multi-stage pipelines:

| Template | Stages Executed Inside Unmodified Audio Studio + QA |
| :--- | :--- |
| `podcast_cleanup` | 1. Pre-edit QA (`audio_inspect` + loudness/silence) -> 2. Open working copy -> 3. High-pass filter + Noise reduction + Compressor -> 4. Normalize loudness (`-16 LUFS` stereo / `-19 LUFS` mono target) -> 5. Export WAV + post-edit QA verification |
| `dialogue_edit` | 1. Inspect & detect long silences -> 2. Open working copy -> 3. Trim/silence cleanup + De-esser / EQ -> 4. Checkpoint backup -> 5. Export WAV + verify duration & peak headroom |
| `music_mastering_qa` | 1. Pre-master loudness, peak, phase & mono-compatibility check -> 2. Open working copy -> 3. Parametric EQ + Mastering Limiter / Normalize -> 4. Export WAV -> 5. Independent EBU R128 + clipping + mono-compatibility QA report |
| `multitrack_podcast_mix` | 1. Open multitrack session -> 2. Add voice & music tracks -> 3. Import clips onto tracks -> 4. Set track gain/pan/mute/solo & arrange clips -> 5. Mixdown/export + independent QA validation |

---

## 3. Human-in-the-Loop Live Collaboration

Because Chromium runs **headed by default**, you can watch every step live and take over at any time:

1. **Watch Live:** Launch a session (`audiostudio_launch`) and watch Audio Studio open in the isolated Chromium window. Optionally call `audiostudio_set_live_pacing(pacing_ms=400)` or set `live_pacing_ms: 400` in `config/settings.yaml` to slow down rapid multi-step chains for easier visual review.
2. **Pause for Human Review:** An agent (or workflow checkpoint) calls `audiostudio_pause_for_user()`. While paused, mutating agent calls are blocked with `USER_INTERVENTION_DETECTED`.
3. **Edit Manually in Chromium:** Adjust a fade, audition playback, or tweak an effect slider directly in the live Audio Studio window.
4. **Resume Automation:** Call `audiostudio_resume_after_user()`. The bridge re-syncs the active document state from Audio Studio before executing the next stage.

---

## 4. Honest Handling of Unsupported Operations

If a workflow requests a capability that the audited commit of Audio Studio does not expose natively:
- `waveform_split` -> returns `UNSUPPORTED_OPERATION` (use `waveform_trim`, `waveform_cut`, or multitrack clip slicing instead).
- Ogg Vorbis or VBR MP3 export -> returns `UNSUPPORTED_OPERATION` (Audio Studio natively exports WAV, FLAC, and CBR MP3; if you explicitly want FFmpeg transcoding afterward, call `external_audio_process` with `explicit_external=true`).
