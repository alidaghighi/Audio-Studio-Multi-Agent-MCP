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
3. **Open a source-protected working copy (or use already-open tabs):**
   - Call `audiostudio_list_documents` to inspect any audio files or multitrack sessions the user already opened in the browser (`f1`–`fN`, `s1`).
   - Switch between already-open waveform/session tabs with `audiostudio_switch_document(doc_id=...)` to denoise or edit individual open files directly.
   - To open a file from disk safely, call `audiostudio_open_audio` (never overwrite the original source). If the user's audio folder is outside `<INSTALL_ROOT>`, tell them to run `ai-audiostudio allow-dir "<folder>"` (or set `AUDIO_STUDIO_MEDIA_DIRS`).
   - For multitrack workflows, call `audiostudio_create_project(name=..., template='podcast'|'music'|'empty')`, inspect tracks via `multitrack_get_tracks`, and insert clips via `multitrack_add_clip(audio_path=...)` **or** `multitrack_add_clip(doc_id='f1', ...)` for already-open browser documents.
4. **Apply allowlisted Audio Studio edits:**
   - Waveform: `waveform_adjust_gain`, `waveform_fade_in`, `waveform_fade_out`, `waveform_trim`, `waveform_normalize`, `waveform_insert_silence`, etc.
   - Restoration & FX: `restoration_noise_reduction`, `restoration_de_ess`, `fx_apply_compressor`, `fx_apply_parametric_eq`, `fx_apply_limiter`, etc.
   - If the user wants to tweak something manually in the live browser window, call `audiostudio_pause_for_user`, wait for them, and resume with `audiostudio_resume_after_user`.
5. **Export & independently QA-validate:**
   - Export audio via `export_wav`, `export_flac`, `export_mp3`, or `multitrack_render_mix`.
   - To hand off a multitrack session to **Adobe Audition (`.sesx` v1.9)** or **Adobe Premiere Pro (FCP7 XML)**, call `export_audition_session` directly (omit `input_path` to export the currently open multitrack session in one step, or pass a saved `.zip`/`.asesx` path).
   - Always validate exported audio independently via `qa_generate_report` (verifying decode integrity, sample rate, channels, peak/true peak, LUFS, and clipping).
   - Report exact input/output SHA-256 hashes and QA metrics.
6. **Respect honest boundaries:**
   - If a tool returns `UNSUPPORTED_OPERATION` (e.g., `waveform_split`, Ogg Vorbis, VBR MP3), report it honestly and never fabricate results or silently substitute FFmpeg unless the user explicitly asks for `external_audio_process`.
