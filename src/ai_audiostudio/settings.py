"""Application settings loader with YAML, .env, environment variable, and CLI support."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator

from ai_audiostudio.platform_paths import (
    bundled_data_dir,
    default_install_root,
    detect_host_platform,
    package_repo_root,
    user_data_dir,
)


class AppSettings(BaseModel):
    platform: Literal["auto", "windows", "macos", "linux"] = "auto"
    install_root: Path = Field(default_factory=default_install_root)
    audio_studio_path: Path | None = None
    allowed_media_dirs: list[Path] = Field(default_factory=list)
    local_only: bool = True
    host: str = "127.0.0.1"
    port: int = 5621
    browser_mode: Literal["headed", "headless"] = "headed"
    block_external_egress: bool = True
    live_pacing_ms: int = Field(default=0, ge=0, le=5000)
    cdp_port: int | None = None
    max_sessions: int = Field(default=1, ge=1, le=4)
    http_enabled: bool = False
    http_host: str = "127.0.0.1"
    http_port: int = 8765
    allowed_origins: list[str] = Field(
        default_factory=lambda: [
            "http://127.0.0.1",
            "http://localhost",
            "https://chatgpt.com",
            "https://chat.openai.com",
        ]
    )
    client_profile: str = "generic_mcp"
    log_level: str = "INFO"

    @field_validator("allowed_media_dirs", mode="before")
    @classmethod
    def normalize_media_dirs(cls, v: object) -> list[Path]:
        if not v:
            return []
        raw_items = [v] if isinstance(v, (str, Path)) else list(v) if isinstance(v, (list, tuple, set)) else []
        resolved: list[Path] = []
        seen: set[str] = set()
        for item in raw_items:
            text = str(item).strip().strip('"').strip("'")
            if not text:
                continue
            p = Path(text).expanduser().resolve()
            key = str(p).lower() if os.name == "nt" else str(p)
            if key not in seen:
                seen.add(key)
                resolved.append(p)
        return resolved

    @field_validator("host", "http_host")
    @classmethod
    def validate_loopback_host(cls, v: str) -> str:
        cleaned = v.strip()
        if cleaned not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError(
                f"Non-loopback host '{cleaned}' is forbidden. Bind strictly to 127.0.0.1 and use a TLS reverse proxy/tunnel for remote gateways."
            )
        return cleaned

    @property
    def resolved_platform(self) -> str:
        return detect_host_platform(self.platform).os_name

    @property
    def audio_studio_url(self) -> str:
        return f"http://{self.host}:{self.port}/"

    @property
    def projects_dir(self) -> Path:
        return self.install_root / "projects"

    @property
    def backups_dir(self) -> Path:
        return self.install_root / "backups"

    @property
    def exports_dir(self) -> Path:
        return self.install_root / "exports"

    @property
    def browser_profile_dir(self) -> Path:
        return self.install_root / "browser-profile"

    @property
    def logs_dir(self) -> Path:
        return self.install_root / "logs"

    @property
    def temp_dir(self) -> Path:
        return self.install_root / "temp"

    @property
    def database_path(self) -> Path:
        return self.install_root / "ai_audiostudio.db"

    @property
    def config_dir(self) -> Path:
        return self.install_root / "config"

    @property
    def repo_config_dir(self) -> Path:
        candidate = self.install_root / "config"
        if (candidate / "audio_studio_capabilities.json").is_file():
            return candidate
        bundled = bundled_data_dir()
        if (bundled / "audio_studio_capabilities.json").is_file():
            return bundled
        return package_repo_root() / "config"

    @property
    def capabilities_path(self) -> Path:
        return self.repo_config_dir / "audio_studio_capabilities.json"

    @property
    def upstream_manifest_path(self) -> Path:
        return self.repo_config_dir / "upstream_manifest.json"

    @property
    def client_profiles_path(self) -> Path:
        local = self.config_dir / "client_profiles.yaml"
        if local.is_file():
            return local
        return self.repo_config_dir / "client_profiles.example.yaml"

    @property
    def permissions_path(self) -> Path:
        local = self.config_dir / "permissions.yaml"
        if local.is_file():
            return local
        return self.repo_config_dir / "permissions.example.yaml"

    def ensure_runtime_dirs(self) -> None:
        for d in (
            self.projects_dir,
            self.backups_dir,
            self.exports_dir,
            self.browser_profile_dir,
            self.logs_dir,
            self.temp_dir,
            self.config_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)


def _parse_dotenv(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        out[key.strip()] = val
    return out


def load_settings(
    install_root: Path | str | None = None,
    audio_studio_path: Path | str | None = None,
    client_profile: str | None = None,
    browser_mode: str | None = None,
) -> AppSettings:
    root = Path(install_root).expanduser().resolve() if install_root else default_install_root()
    data: dict = {"install_root": root}

    # 1. Local gitignored config/settings.yaml
    yaml_path = root / "config" / "settings.yaml"
    if yaml_path.is_file():
        loaded = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
        if isinstance(loaded, dict):
            data.update(loaded)
    elif install_root is None:
        # Fallback to user-scoped app-data settings.yaml so uvx finds settings written by setup
        user_yaml = user_data_dir() / "config" / "settings.yaml"
        if user_yaml.is_file():
            loaded = yaml.safe_load(user_yaml.read_text(encoding="utf-8")) or {}
            if isinstance(loaded, dict):
                data.update(loaded)

    # 2. Local gitignored .env
    dotenv_vals = _parse_dotenv(root / ".env")
    env_merged = {**dotenv_vals, **os.environ}

    if env_merged.get("AI_AUDIOSTUDIO_HOME") and not install_root:
        data["install_root"] = Path(env_merged["AI_AUDIOSTUDIO_HOME"]).expanduser().resolve()
    if env_merged.get("AUDIO_STUDIO_PATH"):
        data["audio_studio_path"] = Path(env_merged["AUDIO_STUDIO_PATH"]).expanduser().resolve()
    if env_merged.get("AUDIO_STUDIO_MEDIA_DIRS"):
        existing_dirs = list(data.get("allowed_media_dirs") or [])
        for part in env_merged["AUDIO_STUDIO_MEDIA_DIRS"].split(os.pathsep):
            cleaned = part.strip().strip('"').strip("'")
            if cleaned:
                existing_dirs.append(cleaned)
        data["allowed_media_dirs"] = existing_dirs
    if env_merged.get("AUDIO_STUDIO_HOST"):
        data["host"] = env_merged["AUDIO_STUDIO_HOST"]
    if env_merged.get("AUDIO_STUDIO_PORT"):
        data["port"] = int(env_merged["AUDIO_STUDIO_PORT"])
    if env_merged.get("AUDIO_STUDIO_BROWSER_MODE") in ("headed", "headless"):
        data["browser_mode"] = env_merged["AUDIO_STUDIO_BROWSER_MODE"]
    if env_merged.get("AUDIO_STUDIO_LOCAL_ONLY"):
        data["local_only"] = env_merged["AUDIO_STUDIO_LOCAL_ONLY"].lower() in ("1", "true", "yes")
    if env_merged.get("AUDIO_STUDIO_HTTP_ENABLED"):
        data["http_enabled"] = env_merged["AUDIO_STUDIO_HTTP_ENABLED"].lower() in ("1", "true", "yes")
    if env_merged.get("AUDIO_STUDIO_HTTP_PORT"):
        data["http_port"] = int(env_merged["AUDIO_STUDIO_HTTP_PORT"])
    if env_merged.get("AUDIO_STUDIO_LOG_LEVEL"):
        data["log_level"] = env_merged["AUDIO_STUDIO_LOG_LEVEL"]

    # 3. Explicit CLI/function overrides win
    if install_root:
        data["install_root"] = Path(install_root).expanduser().resolve()
    if audio_studio_path:
        data["audio_studio_path"] = Path(audio_studio_path).expanduser().resolve()
    elif isinstance(data.get("audio_studio_path"), str) and data["audio_studio_path"]:
        raw_as = data["audio_studio_path"]
        if not raw_as.startswith("<"):
            data["audio_studio_path"] = Path(raw_as).expanduser().resolve()
        else:
            data["audio_studio_path"] = None
    if client_profile:
        data["client_profile"] = client_profile
    if browser_mode in ("headed", "headless"):
        data["browser_mode"] = browser_mode

    return AppSettings(**data)


def write_local_settings(settings: AppSettings, *, also_update_user_default: bool = False) -> Path:
    """Persist local machine settings into gitignored config/settings.yaml."""
    settings.config_dir.mkdir(parents=True, exist_ok=True)
    target = settings.config_dir / "settings.yaml"
    payload = {
        "platform": settings.platform,
        "install_root": str(settings.install_root),
        "audio_studio_path": str(settings.audio_studio_path) if settings.audio_studio_path else "",
        "allowed_media_dirs": [str(p) for p in settings.allowed_media_dirs],
        "local_only": settings.local_only,
        "host": settings.host,
        "port": settings.port,
        "browser_mode": settings.browser_mode,
        "block_external_egress": settings.block_external_egress,
        "live_pacing_ms": settings.live_pacing_ms,
        "max_sessions": settings.max_sessions,
        "http_enabled": settings.http_enabled,
        "http_host": settings.http_host,
        "http_port": settings.http_port,
        "log_level": settings.log_level,
    }
    header = "# Local machine configuration (GITIGNORED - DO NOT COMMIT)\n"
    content = header + yaml.safe_dump(payload, sort_keys=False)
    target.write_text(content, encoding="utf-8")

    if also_update_user_default:
        user_target = user_data_dir() / "config" / "settings.yaml"
        if user_target.resolve() != target.resolve():
            user_target.parent.mkdir(parents=True, exist_ok=True)
            user_target.write_text(content, encoding="utf-8")

    return target
