# Backup & Restore Guide

Source audio protection is enabled by default for every session and MCP tool call.

---

## 1. How Source Files Are Protected

1. **Source Hashing:** Whenever `project_open_audio` opens a file, its SHA-256 hash is computed and logged to the SQLite `file_provenance` table.
2. **Working-Copy Isolation:** Audio Studio never edits your original file in place. A working copy is created inside `<INSTALL_ROOT>/projects/` before loading into the browser bridge.
3. **Automatic Backup Checkpoints:** A timestamped backup is written to `<INSTALL_ROOT>/backups/` on intake and whenever `project_create_backup` is called before major edit stages.
4. **Atomic Exports:** Exported files are downloaded to `<INSTALL_ROOT>/temp/`, verified with SHA-256 + `ffprobe` decode integrity, and moved atomically into `<INSTALL_ROOT>/exports/` without overwriting the original source file.

---

## 2. Creating Manual Checkpoints

Via MCP tool:
- `project_create_backup(source_path="<working-copy-path>", label="pre-mastering")`
- `project_list_backups()`

---

## 3. Restoring From a Backup

1. List available backups via `project_list_backups()` or inspect `<INSTALL_ROOT>/backups/`.
2. Verify the backup's SHA-256 checksum matches the recorded provenance entry in SQLite (`logs/` / `projects/` metadata).
3. Copy or reopen the desired backup via `project_open_audio(file_path="<backup-path>")` to resume editing in Audio Studio from that exact checkpoint.
4. Your original source recording remains untouched at its original location at all times.
