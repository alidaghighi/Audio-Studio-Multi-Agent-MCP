#!/usr/bin/env python3
"""Build downloadable client bundles into dist/ (Claude Desktop .mcpb and Antigravity plugin .zip)."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DIST_DIR = REPO_ROOT / "dist"


def _zip_directory(src_dir: Path, out_file: Path, *, root_prefix: str = "") -> Path:
    out_file.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_file, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(src_dir.rglob("*")):
            if path.is_file():
                rel = path.relative_to(src_dir).as_posix()
                arcname = f"{root_prefix}/{rel}" if root_prefix else rel
                zf.write(path, arcname=arcname)
    return out_file


def build_all() -> dict[str, str]:
    mcpb_src = REPO_ROOT / "integrations" / "claude-desktop-mcpb"
    manifest = json.loads((mcpb_src / "manifest.json").read_text(encoding="utf-8"))
    version = manifest["version"]

    mcpb_out = _zip_directory(mcpb_src, DIST_DIR / f"ai-audiostudio-mcp-{version}.mcpb")

    ag_src = REPO_ROOT / "integrations" / "antigravity-plugin"
    ag_out = _zip_directory(
        ag_src,
        DIST_DIR / f"ai-audiostudio-mcp-{version}-antigravity-plugin.zip",
        root_prefix="ai-audiostudio",
    )

    return {
        "claude_desktop_mcpb": str(mcpb_out.relative_to(REPO_ROOT).as_posix()),
        "antigravity_plugin_zip": str(ag_out.relative_to(REPO_ROOT).as_posix()),
    }


def main() -> int:
    built = build_all()
    print(json.dumps(built, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
