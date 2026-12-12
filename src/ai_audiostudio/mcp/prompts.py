"""Reusable multi-agent MCP workflow prompts."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP


def register_prompts(mcp: FastMCP) -> None:
    @mcp.prompt()
    def podcast_cleanup_workflow(input_path: str, output_path: str, target_lufs: float = -16.0) -> str:
        """Guided multi-agent podcast cleanup, mastering, export, and QA workflow inside live Audio Studio."""
        return (
            f"Run a clean, source-preserving podcast cleanup workflow on '{input_path}' -> '{output_path}':\n"
            "1. Call audiostudio_verify_upstream_integrity and audio_inspect_file on the source file.\n"
            "2. Ensure headed Audio Studio is launched (audiostudio_launch) so the user can watch live.\n"
            "3. Open a working copy via audiostudio_open_audio (never overwrite the original source).\n"
            "4. Apply restoration_noise_reduction(method='denoise') and restoration_de_ess().\n"
            "5. Export WAV via export_wav(output_path=...) and verify loudness against "
            f"target_lufs={target_lufs} LUFS using master_validate_target and qa_generate_report.\n"
            "6. Report input/output SHA-256 hashes, exact Audio Studio edits applied, and QA outcome."
        )

    @mcp.prompt()
    def dialogue_edit_workflow(input_path: str, output_path: str, gain_db: float = 0.0) -> str:
        """Guided non-destructive dialogue editing and QA validation workflow."""
        return (
            f"Edit dialogue recording '{input_path}' and export to '{output_path}':\n"
            "1. Inspect source with audio_inspect_file and qa_check_silence.\n"
            "2. Launch headed Audio Studio (audiostudio_launch) and open working copy (audiostudio_open_audio).\n"
            f"3. Apply waveform_adjust_gain(gain_db={gain_db}), waveform_fade_in, and waveform_fade_out as needed.\n"
            "4. Export via export_wav and confirm independent decode & loudness QA via qa_generate_report."
        )

    @mcp.prompt()
    def multitrack_mixdown_workflow(session_name: str, voice_path: str, music_path: str, output_path: str) -> str:
        """Guided multitrack assembly, mixing, mixdown, and independent QA workflow."""
        return (
            f"Create multitrack session '{session_name}' with voice '{voice_path}' and music '{music_path}':\n"
            "1. Call audiostudio_launch and audiostudio_create_project(name=..., template='podcast').\n"
            "2. Inspect tracks via multitrack_get_tracks and add clips via multitrack_add_clip.\n"
            "3. Balance levels via mix_set_track_levels and pan via mix_set_pan.\n"
            "4. Save project archive via audiostudio_save_project (automatic checkpoint) and render mixdown via multitrack_render_mix(export_path=...).\n"
            "5. Validate rendered mixdown with qa_generate_report."
        )
