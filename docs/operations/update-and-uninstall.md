# Update & Uninstall Guide

---

## 1. Updating the Integration Repository

To pull updates to this MCP server repository:

```bash
git pull
uv sync --python 3.12
ai-audiostudio diagnose
```

Check upstream Audio Studio commit alignment without modifying your external Audio Studio checkout:

**Windows:**
```powershell
.\scripts\windows\update.ps1
.\scripts\windows\check_drift.ps1
```

**macOS / Linux:**
```bash
./scripts/unix/update.sh
./scripts/unix/check_drift.sh
```

> [!IMPORTANT]
> `ai-audiostudio update` **never mutates** an externally owned `HeyPuter/everything` checkout. See [`docs/upstream-integrity-and-drift.md`](../upstream-integrity-and-drift.md) for the test-gated workflow when you intentionally pull a newer upstream commit.

---

## 2. Safe Uninstall

Uninstall removes only disposable runtime caches (`browser-profile/`, `temp/`, `logs/`, and optionally `.venv/`). It **strictly preserves**:
- All user source audio files
- `<INSTALL_ROOT>/projects/`
- `<INSTALL_ROOT>/exports/`
- `<INSTALL_ROOT>/backups/`
- Your external `<AUDIO_STUDIO_PATH>` checkout

### Dry Run (Default — Deletes Nothing)

**Windows:**
```powershell
.\scripts\windows\uninstall.ps1
```

**macOS / Linux:**
```bash
./scripts/unix/uninstall.sh
```

### Confirm Cleanup

```bash
# Remove browser-profile/, temp/, logs/ (preserves projects/, exports/, backups/, .venv/)
ai-audiostudio uninstall --yes

# Also remove the local .venv/
ai-audiostudio uninstall --yes --remove-venv
```

To disconnect MCP clients, remove the `"audio-studio"` entry from your Claude Desktop, Cursor, or VS Code MCP config file.
