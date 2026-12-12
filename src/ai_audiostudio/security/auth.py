"""OS credential store auth, bearer token management, and Origin/Host DNS-rebinding guards."""

from __future__ import annotations

import hmac
import json
import os
import secrets
import stat
from pathlib import Path
from urllib.parse import urlparse

import keyring

SERVICE_NAME = "ai-audiostudio-mcp"


class SecretStore:
    """Stores tokens in the host OS credential store (Windows Credential Manager, macOS Keychain,
    Linux Secret Service) with an owner-only restricted file fallback under <INSTALL_ROOT>/config/."""

    def __init__(self, fallback_path: Path, service_name: str = SERVICE_NAME) -> None:
        self.fallback_path = fallback_path
        self.service_name = service_name

    def set_secret(self, key: str, value: str) -> str:
        try:
            keyring.set_password(self.service_name, key, value)
            return "keyring"
        except Exception:
            self._write_fallback(key, value)
            return "restricted_file"

    def get_secret(self, key: str) -> str | None:
        try:
            val = keyring.get_password(self.service_name, key)
            if val is not None:
                return val
        except Exception:
            pass
        return self._read_fallback().get(key)

    def delete_secret(self, key: str) -> None:
        try:
            keyring.delete_password(self.service_name, key)
        except Exception:
            pass
        data = self._read_fallback()
        if key in data:
            del data[key]
            self._save_fallback_dict(data)

    def ensure_token(self, key: str) -> tuple[str, str]:
        existing = self.get_secret(key)
        if existing:
            return existing, "existing"
        token = secrets.token_urlsafe(32)
        backend = self.set_secret(key, token)
        return token, backend

    def _read_fallback(self) -> dict[str, str]:
        if not self.fallback_path.is_file():
            return {}
        try:
            raw = json.loads(self.fallback_path.read_text(encoding="utf-8"))
            return {str(k): str(v) for k, v in raw.items()} if isinstance(raw, dict) else {}
        except Exception:
            return {}

    def _write_fallback(self, key: str, value: str) -> None:
        data = self._read_fallback()
        data[key] = value
        self._save_fallback_dict(data)

    def _save_fallback_dict(self, data: dict[str, str]) -> None:
        self.fallback_path.parent.mkdir(parents=True, exist_ok=True)
        self.fallback_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        if os.name != "nt":
            os.chmod(self.fallback_path, stat.S_IRUSR | stat.S_IWUSR)


def verify_bearer_token(provided: str | None, expected: str | None) -> bool:
    if not provided or not expected:
        return False
    token = provided.strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if not token:
        return False
    return hmac.compare_digest(token.encode("utf-8"), expected.encode("utf-8"))


def validate_host_header(host: str | None, allowed_ports: set[int] | None = None) -> bool:
    """Prevent DNS rebinding against local loopback HTTP listeners."""
    if not host:
        return False
    raw = host.strip().lower()
    if raw.startswith("[::1]"):
        hostname = "::1"
        rest = raw[5:]
        port_str = rest[1:] if rest.startswith(":") else None
    elif ":" in raw:
        hostname, port_str = raw.rsplit(":", 1)
    else:
        hostname, port_str = raw, None

    if hostname not in ("127.0.0.1", "localhost", "::1"):
        return False
    if port_str is not None:
        if not port_str.isdigit():
            return False
        if allowed_ports is not None and int(port_str) not in allowed_ports:
            return False
    return True


def validate_origin_header(origin: str | None, allowed_origins: list[str]) -> bool:
    """Validate Origin header on Streamable HTTP endpoints; missing Origin allowed for non-browser clients."""
    if not origin:
        return True
    parsed = urlparse(origin.strip())
    if not parsed.scheme or not parsed.hostname:
        return False
    normalized = f"{parsed.scheme.lower()}://{parsed.hostname.lower()}"
    normalized_with_port = (
        f"{normalized}:{parsed.port}" if parsed.port else normalized
    )
    allowed_set = {a.rstrip("/").lower() for a in allowed_origins}
    return normalized in allowed_set or normalized_with_port in allowed_set
