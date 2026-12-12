"""SHA-256 hashing utilities for source protection, export verification, and upstream integrity."""

from __future__ import annotations

import hashlib
from pathlib import Path

BINARY_EXTENSIONS = frozenset({
    ".png", ".ico", ".wasm", ".jpg", ".jpeg", ".gif", ".webp",
    ".woff", ".woff2", ".ttf", ".zip", ".wav", ".mp3", ".flac",
    ".ogg", ".opus", ".m4a", ".aif", ".aiff",
})


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_git_normalized(path: Path) -> str:
    """Compute SHA-256 normalizing CRLF -> LF for non-binary text files (matches Git HEAD blob hashes across OSes)."""
    data = path.read_bytes()
    if path.suffix.lower() not in BINARY_EXTENSIONS and b"\x00" not in data[:8192]:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()
