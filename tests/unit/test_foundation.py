"""Unit tests for Phase 2 foundation: paths, settings, security, files, SQLite, integrity."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from pydantic import ValidationError

from ai_audiostudio.audiostudio.capabilities import CapabilityMatrix
from ai_audiostudio.audiostudio.integrity import assert_upstream_unmodified, verify_upstream_integrity
from ai_audiostudio.bridge.protocol import (
    BridgeRequest,
    BridgeResponse,
    ErrorCode,
    ExecutionProvenance,
    ToolError,
)
from ai_audiostudio.files.backups import BackupManager
from ai_audiostudio.files.hashing import sha256_file, sha256_git_normalized
from ai_audiostudio.files.validation import resolve_within_roots, sanitize_filename
from ai_audiostudio.files.workspace import WorkspaceManager
from ai_audiostudio.logging_config import redact_secrets
from ai_audiostudio.platform_paths import client_config_path, venv_executable
from ai_audiostudio.security.auth import (
    SecretStore,
    validate_host_header,
    validate_origin_header,
    verify_bearer_token,
)
from ai_audiostudio.security.permissions import PermissionEngine
from ai_audiostudio.settings import AppSettings, load_settings
from ai_audiostudio.storage.database import Database
from ai_audiostudio.storage.models import JobState


@pytest.mark.unit
def test_paths_with_spaces_and_traversal_blocked(tmp_path: Path) -> None:
    root = tmp_path / "Audio Studio Workspace With Spaces"
    root.mkdir()
    exports = root / "exports"
    exports.mkdir()
    sample = exports / "take 01.wav"
    sample.write_bytes(b"RIFFdata")

    resolved = resolve_within_roots(sample, [root], must_exist=True)
    assert resolved == sample.resolve()

    outside = tmp_path / "secret.wav"
    outside.write_bytes(b"outside")
    with pytest.raises(ToolError) as exc_info:
        resolve_within_roots(exports / ".." / ".." / "secret.wav", [root])
    assert exc_info.value.code == ErrorCode.PATH_OUTSIDE_WORKSPACE

    assert sanitize_filename("../bad:name*?.wav") == "bad_name_.wav"


@pytest.mark.unit
def test_cross_platform_client_paths(tmp_path: Path) -> None:
    root = tmp_path / "My MCP Dir"
    win_exe = venv_executable(root, "ai-audiostudio-mcp", os_name="windows")
    mac_exe = venv_executable(root, "ai-audiostudio-mcp", os_name="macos")
    assert win_exe.as_posix().endswith(".venv/Scripts/ai-audiostudio-mcp.exe")
    assert mac_exe.as_posix().endswith(".venv/bin/ai-audiostudio-mcp")

    assert client_config_path("claude_desktop", os_name="windows").name == "claude_desktop_config.json"
    assert client_config_path("claude_desktop", os_name="macos").as_posix().endswith(
        "Library/Application Support/Claude/claude_desktop_config.json"
    )
    assert client_config_path("cursor", install_root=root).as_posix().endswith(".cursor/mcp.json")
    assert client_config_path("vscode", install_root=root).as_posix().endswith(".vscode/mcp.json")


@pytest.mark.unit
def test_settings_rejects_non_loopback_host(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        AppSettings(install_root=tmp_path, host="0.0.0.0")
    with pytest.raises(ValidationError):
        AppSettings(install_root=tmp_path, http_host="192.168.1.10")

    s = load_settings(install_root=tmp_path)
    assert s.host == "127.0.0.1"
    assert s.browser_mode == "headed"
    assert s.local_only is True
    assert s.http_enabled is False


@pytest.mark.unit
def test_security_auth_and_headers(tmp_path: Path) -> None:
    assert validate_host_header("127.0.0.1:8765", {8765})
    assert validate_host_header("localhost:8765", {8765})
    assert not validate_host_header("evil.example.com:8765", {8765})
    assert not validate_host_header("127.0.0.1:9999", {8765})

    assert validate_origin_header(None, ["http://127.0.0.1"])
    assert validate_origin_header("https://chatgpt.com", ["https://chatgpt.com"])
    assert not validate_origin_header("https://evil.example.com", ["https://chatgpt.com"])

    assert verify_bearer_token("Bearer abc123", "abc123")
    assert not verify_bearer_token("Bearer wrong", "abc123")

    store = SecretStore(tmp_path / "secrets.json", service_name="ai-audiostudio-test-nonexistent")
    store._write_fallback("test_key", "super_secret_val")
    assert store._read_fallback()["test_key"] == "super_secret_val"
    assert "[REDACTED]" in redact_secrets("Authorization: Bearer secret123456789")


@pytest.mark.unit
def test_permissions_scopes_confirmation_and_injection_rejection(tmp_path: Path) -> None:
    db = Database(tmp_path / "test.db")
    try:
        profiles_file = Path(__file__).resolve().parents[2] / "config" / "client_profiles.example.yaml"
        perms = PermissionEngine(profiles_file, db)

        # Allowed scope
        perms.check_scope(profile_name="claude_desktop", required_scope="read", operation="audiostudio_get_status")

        # Denied scope (external_processing not granted to claude_desktop by default)
        with pytest.raises(ToolError) as exc:
            perms.check_scope(
                profile_name="claude_desktop",
                required_scope="external_processing",
                operation="external_audio_process",
            )
        assert exc.value.code == ErrorCode.PERMISSION_DENIED

        # Destructive denied by default
        with pytest.raises(ToolError) as exc_dest:
            perms.check_scope(
                profile_name="claude_desktop",
                required_scope="destructive",
                operation="delete_source",
                destructive=True,
            )
        assert exc_dest.value.code == ErrorCode.PERMISSION_DENIED

        # Arbitrary JS/shell permanently rejected
        for bad_op in ("execute_arbitrary_js", "eval_in_page", "arbitrary_shell_exec", "run_powershell"):
            with pytest.raises(ToolError) as exc_bad:
                perms.reject_arbitrary_execution(bad_op)
            assert exc_bad.value.code == ErrorCode.PERMISSION_DENIED

        with pytest.raises(ToolError) as exc_arg:
            perms.reject_arbitrary_execution("effects_apply", {"js": "alert(1)"})
        assert exc_arg.value.code == ErrorCode.PERMISSION_DENIED

        # Confirmation token round-trip
        token = perms.issue_confirmation_token(action="overwrite_file", profile_name="python_agent", summary="test")
        assert db.consume_confirmation_token(token, "overwrite_file", "python_agent") is True
        # Single-use!
        assert db.consume_confirmation_token(token, "overwrite_file", "python_agent") is False
    finally:
        db.close()


@pytest.mark.unit
def test_working_copy_and_backup_preserve_source(tmp_path: Path) -> None:
    settings = AppSettings(install_root=tmp_path / "Install Space")
    ws = WorkspaceManager(settings)
    db = Database(settings.database_path)
    try:
        src = settings.projects_dir / "source recording.wav"
        src.write_bytes(b"RIFF1234WAVEfmt ")
        orig_hash = sha256_file(src)

        working, recorded_hash = ws.create_working_copy(src, job_id="job123456")
        assert recorded_hash == orig_hash
        assert working != src
        assert working.is_file()

        # Modifying working copy never alters source
        working.write_bytes(b"MODIFIED_WORKING_COPY")
        assert sha256_file(src) == orig_hash

        bm = BackupManager(settings, db)
        cp = bm.create_backup(src, session_id="default", job_id="job123456", label="pre-save")
        assert Path(cp.backup_path).is_file()
        assert cp.sha256 == orig_hash
        assert len(db.list_checkpoints("default")) == 1
    finally:
        db.close()


@pytest.mark.unit
def test_database_job_lifecycle_and_idempotency(tmp_path: Path) -> None:
    db = Database(tmp_path / "jobs.db")
    try:
        j1 = db.create_job(operation="waveform_adjust_gain", client_profile="claude_desktop", idempotency_key="idem-1")
        j2 = db.create_job(operation="waveform_adjust_gain", client_profile="claude_desktop", idempotency_key="idem-1")
        assert j1.job_id == j2.job_id

        updated = db.update_job(j1.job_id, state=JobState.SUCCEEDED, result={"gain_db": 3.0})
        assert updated is not None
        assert updated.state == JobState.SUCCEEDED
        assert updated.result == {"gain_db": 3.0}
    finally:
        db.close()


@pytest.mark.unit
def test_upstream_integrity_detects_modified_and_untracked_files(tmp_path: Path) -> None:
    repo = tmp_path / "fake-everything"
    as_dir = repo / "src" / "audio-studio"
    dev_dir = repo / "dev"
    as_dir.mkdir(parents=True)
    dev_dir.mkdir(parents=True)

    (as_dir / "package.json").write_text('{"name":"audio-studio"}\n', encoding="utf-8")
    (as_dir / "index.html").write_text("<html></html>\n", encoding="utf-8")
    (dev_dir / "puter-localhost.mjs").write_text("export default () => {};\n", encoding="utf-8")

    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()

    manifest_path = tmp_path / "upstream_manifest.json"
    manifest = {
        "upstream_repo_commit_sha": sha,
        "files": {
            "src/audio-studio/package.json": sha256_git_normalized(as_dir / "package.json"),
            "src/audio-studio/index.html": sha256_git_normalized(as_dir / "index.html"),
            "dev/puter-localhost.mjs": sha256_git_normalized(dev_dir / "puter-localhost.mjs"),
        },
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    clean = verify_upstream_integrity(as_dir, manifest_path)
    assert clean.ok is True
    assert clean.source_tree_clean is True
    assert clean.commit_matches is True

    # Simulate modifying a source file
    (as_dir / "index.html").write_text("<html>TAMPERED</html>\n", encoding="utf-8")
    dirty = verify_upstream_integrity(as_dir, manifest_path)
    assert dirty.ok is False
    assert "src/audio-studio/index.html" in dirty.modified_source_files
    with pytest.raises(ToolError) as exc:
        assert_upstream_unmodified(as_dir, manifest_path)
    assert exc.value.code == ErrorCode.SOURCE_TREE_MODIFIED


@pytest.mark.unit
def test_protocol_and_capability_matrix() -> None:
    req = BridgeRequest(operation="audiostudio_get_status")
    resp = BridgeResponse(
        request_id=req.request_id,
        job_id=req.job_id,
        status="succeeded",
        result={"connected": True},
        execution=ExecutionProvenance(execution_route="audio_studio_native_api", upstream_commit="abc"),
    )
    assert resp.protocol_version == "1.0"

    cap_path = Path(__file__).resolve().parents[2] / "config" / "audio_studio_capabilities.json"
    matrix = CapabilityMatrix(cap_path)
    assert matrix.require_supported("waveform_adjust_gain")["execution_route"] == "audio_studio_native_api"
    with pytest.raises(ToolError) as exc:
        matrix.require_supported("waveform_split")
    assert exc.value.code == ErrorCode.UNSUPPORTED_OPERATION


@pytest.mark.unit
def test_allowed_media_dirs_read_only_and_relative_lookup(tmp_path: Path) -> None:
    install_root = tmp_path / "Install Root"
    ext_media = tmp_path / "External Audio Test"
    ext_media.mkdir(parents=True)
    mp3 = ext_media / "intro_music.mp3"
    mp3.write_bytes(b"ID3-fake-mp3-data")

    settings = AppSettings(install_root=install_root, allowed_media_dirs=[ext_media])
    ws = WorkspaceManager(settings)

    # 1. Both absolute path and bare relative filename resolve cleanly from allowed_media_dirs
    assert ws.resolve_input_file(mp3, allow_audio=True, allow_project=False) == mp3.resolve()
    assert ws.resolve_input_file("intro_music.mp3", allow_audio=True, allow_project=False) == mp3.resolve()

    # 2. External media dirs appear in list_files(subdir="media")
    listed = ws.list_files("media")
    assert any(item["name"] == "intro_music.mp3" for item in listed)

    # 3. External media dirs stay strictly read-only (exports cannot overwrite inside them)
    with pytest.raises(ToolError) as exc:
        ws.resolve_output_path(ext_media / "out.wav", default_dir=settings.exports_dir, default_name="out.wav")
    assert exc.value.code == ErrorCode.PATH_OUTSIDE_WORKSPACE

    # 4. Path traversal out of allowed_media_dirs is still blocked
    secret = tmp_path / "outside.wav"
    secret.write_bytes(b"RIFF")
    with pytest.raises(ToolError) as exc2:
        ws.resolve_input_file(secret)
    assert exc2.value.code == ErrorCode.PATH_OUTSIDE_WORKSPACE
