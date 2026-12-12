---
name: audio-studio
description: Edit, mix, restore, master, export, and QA-validate audio inside an unmodified local HeyPuter Audio Studio instance over MCP. Use whenever the user asks to inspect, clean, amplify, normalize, cut/trim, apply DSP effects, mix multitrack stems, or master audio files.
---

# HeyPuter Audio Studio MCP Workflow

Use the `audio-studio` MCP server tools to perform all audio edits cleanly and visibly inside unmodified local HeyPuter Audio Studio (`127.0.0.1:5621`).

## Standard Safe Workflow

1. **Verify integrity & inspect source (read-only):**
   - Call `audiostudio_verify_upstream_integrity` to confirm local Audio Studio is unmodified.
   - Call `audio_inspect_file` (and `qa_check_silence` / `qa_measure_loudness` if relevant) on the input audio.
2. **Launch live headed Chromium:**
   - Call `audiostudio_launch` (headed by default so the user watches every action live).
3. **Open a source-protected working copy:**
   - Call `audiostudio_open_audio` — never overwrite the user's original source recording.
   - For multitrack workflows, call `audiostudio_create_project(name=..., template='podcast'|'music'|'empty')`, inspect tracks via `multitrack_get_tracks`, and add clips with `multitrack_add_clip`.
4. **Apply allowlisted Audio Studio edits:**
   - Waveform: `waveform_adjust_gain`, `waveform_fade_in`, `waveform_fade_out`, `waveform_trim`, `waveform_normalize`, `waveform_insert_silence`, etc.
   - Restoration & FX: `restoration_noise_reduction`, `restoration_de_ess`, `fx_apply_compressor`, `fx_apply_parametric_eq`, `fx_apply_limiter`, etc.
   - If the user wants to tweak something manually in the live browser window, call `audiostudio_pause_for_user`, wait for them, and resume with `audiostudio_resume_after_user`.
5. **Export & independently QA-validate:**
   - Export via `export_wav`, `export_flac`, `export_mp3`, or `multitrack_render_mix`.
   - Always validate exported audio independently via `qa_generate_report` (verifying decode integrity, sample rate, channels, peak/true peak, LUFS, and clipping).
   - Report exact input/output SHA-256 hashes and QA metrics.
6. **Respect honest boundaries:**
   - If a tool returns `UNSUPPORTED_OPERATION` (e.g., `waveform_split`, Ogg Vorbis, VBR MP3), report it honestly and never fabricate results or silently substitute FFmpeg unless the user explicitly asks for `external_audio_process`.
