"""Cross-platform OS detection, workspace path resolution, and client config paths.

Never hardcodes drive letters, usernames, or machine-specific locations.
All paths use pathlib.Path and safely support directories containing spaces.
"""

from __future__ import annotations

import os
import platform
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

PlatformName = Literal["windows", "macos", "linux"]


@dataclass(frozen=True)
class HostPlatform:
    os_name: PlatformName
    os_version: str
    architecture: str
    display_available: bool


def detect_host_platform(override: str = "auto") -> HostPlatform:
    raw = platform.system().lower()
    detected: PlatformName = (
        "windows" if raw == "windows" else "macos" if raw == "darwin" else "linux"
    )
    os_name: PlatformName = detected
    if override in ("windows", "macos", "linux"):
        os_name = override  # type: ignore[assignment]

    if os_name in ("windows", "macos"):
        display_available = True
    else:
        display_available = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))

    return HostPlatform(
        os_name=os_name,
        os_version=platform.platform(),
        architecture=platform.machine().lower(),
        display_available=display_available,
    )


def user_data_dir() -> Path:
    """Return the standard OS user-scoped data directory for ai-audiostudio-mcp."""
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return (base / "ai-audiostudio-mcp").resolve()
    if sys.platform == "darwin":
        return (Path.home() / "Library" / "Application Support" / "ai-audiostudio-mcp").resolve()
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return (base / "ai-audiostudio-mcp").resolve()


def default_install_root() -> Path:
    """Resolve <INSTALL_ROOT> from env var, repo checkout root, or user data dir."""
    env_home = os.environ.get("AI_AUDIOSTUDIO_HOME", "").strip()
    if env_home:
        return Path(env_home).expanduser().resolve()
    # Walk up from this module to find pyproject.toml (editable/clone checkout)
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    # Fallback to user-scoped data dir for wheel/uvx installs
    return user_data_dir()


def package_repo_root() -> Path:
    """Return the package's config/docs root (clone root if present, else install root)."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "config" / "audio_studio_capabilities.json").is_file():
            return parent
    return default_install_root()


def bundled_data_dir() -> Path:
    """Return directory containing static capability/manifest/profile data (wheel data or repo config)."""
    wheel_data = Path(__file__).resolve().parent / "data"
    if (wheel_data / "audio_studio_capabilities.json").is_file():
        return wheel_data
    return package_repo_root() / "config"


def antigravity_plugin_source_dir() -> Path:
    """Return directory containing the bundled Antigravity plugin template files."""
    wheel_plugin = Path(__file__).resolve().parent / "data" / "antigravity-plugin"
    if (wheel_plugin / "plugin.json").is_file():
        return wheel_plugin
    return package_repo_root() / "integrations" / "antigravity-plugin"


def venv_bin_dir(install_root: Path, os_name: PlatformName | None = None) -> Path:
    target_os = os_name or detect_host_platform().os_name
    return install_root / ".venv" / ("Scripts" if target_os == "windows" else "bin")


def venv_executable(install_root: Path, name: str, os_name: PlatformName | None = None) -> Path:
    target_os = os_name or detect_host_platform().os_name
    suffix = ".exe" if target_os == "windows" and not name.endswith(".exe") else ""
    return venv_bin_dir(install_root, target_os) / f"{name}{suffix}"


def find_node_binary() -> Path | None:
    """Locate Node.js across PATH and common version-manager locations without hardcoding users."""
    found = shutil.which("node")
    if found:
        return Path(found)

    candidates: list[Path] = []
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            candidates.append(Path(appdata) / "fnm" / "node-versions")
        local_appdata = os.environ.get("LOCALAPPDATA")
        if local_appdata:
            candidates.append(Path(local_appdata) / "fnm" / "node-versions")
        nvm_home = os.environ.get("NVM_HOME")
        if nvm_home:
            candidates.append(Path(nvm_home))
    else:
        home = Path.home()
        candidates.extend([
            home / ".local" / "share" / "fnm" / "node-versions",
            home / "Library" / "Application Support" / "fnm" / "node-versions",
            home / ".nvm" / "versions" / "node",
        ])

    for root in candidates:
        if not root.is_dir():
            continue
        for entry in sorted(root.iterdir(), reverse=True):
            if not entry.is_dir():
                continue
            for rel in (
                Path("installation") / ("node.exe" if os.name == "nt" else "bin/node"),
                Path("bin") / "node",
                Path("node.exe"),
            ):
                exe = entry / rel
                if exe.is_file():
                    return exe
    return None


def find_npm_binary(node_bin: Path | None = None) -> Path | None:
    found = shutil.which("npm")
    if found:
        return Path(found)
    node = node_bin or find_node_binary()
    if node:
        sibling = node.parent / ("npm.cmd" if os.name == "nt" else "npm")
        if sibling.is_file():
            return sibling
    return None


def find_ffmpeg_binaries() -> tuple[Path | None, Path | None]:
    ff = shutil.which("ffmpeg")
    fp = shutil.which("ffprobe")
    if ff and fp:
        return Path(ff), Path(fp)
    if os.name == "nt":
        local_app = Path(os.environ.get("LOCALAPPDATA", ""))
        winget_links = local_app / "Microsoft" / "WinGet" / "Links"
        if winget_links.is_dir():
            if not ff and (winget_links / "ffmpeg.exe").is_file():
                ff = str(winget_links / "ffmpeg.exe")
            if not fp and (winget_links / "ffprobe.exe").is_file():
                fp = str(winget_links / "ffprobe.exe")
        winget_pkgs = local_app / "Microsoft" / "WinGet" / "Packages"
        if (not ff or not fp) and winget_pkgs.is_dir():
            for pkg in winget_pkgs.glob("Gyan.FFmpeg*"):
                for exe in pkg.rglob("ffmpeg.exe"):
                    ff = ff or str(exe)
                for exe in pkg.rglob("ffprobe.exe"):
                    fp = fp or str(exe)
    return (Path(ff) if ff else None, Path(fp) if fp else None)


def client_config_path(client: str, os_name: PlatformName | None = None, install_root: Path | None = None) -> Path:
    """Return the standard OS-specific configuration file path for supported MCP clients."""
    target_os = os_name or detect_host_platform().os_name
    root = install_root or default_install_root()

    if client == "claude_desktop":
        if target_os == "windows":
            appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
            return Path(appdata) / "Claude" / "claude_desktop_config.json"
        if target_os == "macos":
            return Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
        xdg = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
        return Path(xdg) / "Claude" / "claude_desktop_config.json"

    if client == "cursor":
        return root / ".cursor" / "mcp.json"

    if client == "vscode":
        return root / ".vscode" / "mcp.json"

    if client == "claude_code":
        return root / ".mcp.json"

    if client == "codex":
        return Path.home() / ".codex" / "config.toml"

    if client == "antigravity":
        return Path.home() / ".gemini" / "config" / "plugins" / "ai-audiostudio" / "mcp_config.json"

    if client in ("python_agent", "generic_mcp", "chatgpt_remote"):
        return root / "config" / f"{client}_client.json"

    raise ValueError(f"Unsupported MCP client target: {client}")
