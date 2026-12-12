"""Local Vite process supervisor for unmodified HeyPuter Audio Studio bound strictly to 127.0.0.1."""

from __future__ import annotations

import logging
import os
import socket
import subprocess
import time
import urllib.request
from typing import Any

from ai_audiostudio.audiostudio.integrity import assert_upstream_unmodified
from ai_audiostudio.bridge.protocol import ErrorCode, ToolError
from ai_audiostudio.platform_paths import find_node_binary
from ai_audiostudio.settings import AppSettings

logger = logging.getLogger("ai_audiostudio.supervisor")


def is_port_open(host: str, port: int, timeout: float = 0.5) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        return s.connect_ex((host, port)) == 0


def probe_http(url: str, timeout: float = 2.5) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return {
            "reachable": True,
            "status": resp.status,
            "content_type": resp.headers.get("Content-Type", ""),
        }


class AudioStudioSupervisor:
    """Starts, monitors, and stops the unmodified local Audio Studio Vite server on 127.0.0.1."""

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self._proc: subprocess.Popen[bytes] | None = None
        self._log_fh: Any = None
        self._managed_pid: int | None = None

    @property
    def url(self) -> str:
        return self.settings.audio_studio_url

    @property
    def is_managed_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def is_reachable(self) -> bool:
        if not is_port_open(self.settings.host, self.settings.port):
            return False
        try:
            info = probe_http(self.url, timeout=2.0)
            return info.get("status") == 200
        except Exception:
            return False

    def ensure_running(self, *, timeout_s: float = 25.0, verify_integrity: bool = True) -> dict[str, Any]:
        if verify_integrity:
            assert_upstream_unmodified(
                self.settings.audio_studio_path, self.settings.upstream_manifest_path
            )

        if self.is_reachable():
            return {
                "url": self.url,
                "started_by_supervisor": False,
                "managed_pid": self._managed_pid,
                "status": "running",
            }

        audio_dir = self.settings.audio_studio_path
        if not audio_dir or not audio_dir.is_dir():
            raise ToolError(
                ErrorCode.APP_SERVER_NOT_RUNNING,
                "Configured <AUDIO_STUDIO_PATH> does not exist. Run 'ai-audiostudio install' or set AUDIO_STUDIO_PATH.",
            )

        vite_js = audio_dir / "node_modules" / "vite" / "bin" / "vite.js"
        if not vite_js.is_file():
            raise ToolError(
                ErrorCode.APP_SERVER_NOT_RUNNING,
                "Audio Studio node_modules/vite not found. Run 'npm install' inside <AUDIO_STUDIO_PATH> or 'ai-audiostudio install'.",
            )

        node_bin = find_node_binary()
        if not node_bin:
            raise ToolError(
                ErrorCode.APP_SERVER_NOT_RUNNING,
                "Node.js >= 22.12 binary not found in PATH or fnm/nvm directories.",
            )

        env = os.environ.copy()
        env["PATH"] = str(node_bin.parent) + os.pathsep + env.get("PATH", "")

        cmd = [
            str(node_bin),
            str(vite_js),
            "--host",
            self.settings.host,
            "--port",
            str(self.settings.port),
            "--strictPort",
        ]
        logger.info("Starting unmodified local Audio Studio Vite server on %s", self.url)
        self.settings.logs_dir.mkdir(parents=True, exist_ok=True)
        log_path = self.settings.logs_dir / "audio_studio_vite.log"
        self._log_fh = log_path.open("ab")
        self._proc = subprocess.Popen(
            cmd,
            cwd=str(audio_dir),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=self._log_fh,
            stderr=subprocess.STDOUT,
        )
        self._managed_pid = self._proc.pid

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                rc = self._proc.returncode
                self._close_log()
                tail = log_path.read_text(encoding="utf-8", errors="replace")[-500:] if log_path.is_file() else ""
                raise ToolError(
                    ErrorCode.APP_SERVER_NOT_RUNNING,
                    f"Local Audio Studio Vite server exited prematurely (code {rc}).",
                    details={"stderr_tail": tail},
                )
            if self.is_reachable():
                return {
                    "url": self.url,
                    "started_by_supervisor": True,
                    "managed_pid": self._managed_pid,
                    "status": "running",
                }
            time.sleep(0.25)

        self.stop()
        raise ToolError(
            ErrorCode.APP_SERVER_NOT_RUNNING,
            f"Timed out waiting for local Audio Studio at {self.url}.",
        )

    def _close_log(self) -> None:
        if self._log_fh is not None:
            try:
                self._log_fh.close()
            except Exception:
                pass
            self._log_fh = None

    def stop(self) -> bool:
        if self._proc is None:
            self._close_log()
            return False
        if self._proc.poll() is None:
            logger.info("Stopping managed Audio Studio Vite server (pid=%s)", self._proc.pid)
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None
        self._managed_pid = None
        self._close_log()
        return True

    def status(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "host": self.settings.host,
            "port": self.settings.port,
            "reachable": self.is_reachable(),
            "managed_running": self.is_managed_running,
            "managed_pid": self._managed_pid,
        }
