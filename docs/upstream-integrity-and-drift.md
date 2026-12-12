# Upstream Integrity & Drift Management

This project treats external `HeyPuter/everything/src/audio-studio` as **strictly read-only**. It never patches, edits, or injects code into the upstream repository.

---

## 1. How Zero-Modification Is Enforced

Before starting or attaching to local Audio Studio, `verify_upstream_integrity()` performs two independent checks:

1. **Git Worktree Inspection (`git status --porcelain`):**
   - Verifies that zero tracked source files (`src/`, `index.html`, `vite.config.js`, `package.json`, `dev/puter-localhost.mjs`, etc.) are modified and zero untracked files have been introduced inside `src/audio-studio`.
2. **Canonical SHA-256 Manifest Verification (`config/upstream_manifest.json`):**
   - Compares every file in `src/audio-studio/**` and `dev/puter-localhost.mjs` against the pinned manifest of 703 canonical Git `HEAD` blob SHA-256 hashes (normalizing CRLF to LF for text blobs so cross-platform Git checkouts verify identically on Windows, macOS, and Linux).
   - If any source file is modified, missing, or added, the integrity guard raises `UPSTREAM_MODIFIED` and blocks startup.

### Sparse Checkout Note

For users who do not already have `HeyPuter/everything` cloned locally, `ai-audiostudio install --sparse-checkout` clones only the two directories required by `vite.config.js` into gitignored `<INSTALL_ROOT>/upstream/everything`:
- `src/audio-studio`
- `dev` (contains `dev/puter-localhost.mjs`, imported by `src/audio-studio/vite.config.js`)

---

## 2. Live Drift Detection (`check-drift`)

Because we drive unmodified Audio Studio externally, an upstream UI or command-name change could break an adapter if unchecked. The drift detector (`ai-audiostudio check-drift` and `tests/drift/test_upstream_drift.py`) launches local Audio Studio and verifies live in Chromium that:

- Top-level menu triggers (`File`, `Edit`, `Effects`, `Multitrack`, `View`, etc.) are present and visible.
- `File` popup menu `.menu-label` items (including `Open from This Device...`) match expected labels.
- `window.as` exposes the audited command IDs, `effectsRack`, `multitrack`, and `engine` surfaces required by `config/audio_studio_capabilities.json`.
- External egress blocking is active and produces zero fatal page errors.

If any binding drifts, the check fails loudly with error code `UPSTREAM_UI_DRIFT_DETECTED` and an exact list of broken selectors or commands.

---

## 3. Guided Upstream Commit Update Workflow

`ai-audiostudio update` **never mutates** an externally owned `HeyPuter/everything` checkout automatically. To move to a newer upstream commit safely:

1. Check current alignment:
   ```bash
   ai-audiostudio update
   ```
2. Update your local `HeyPuter/everything` checkout to the target commit manually (e.g., `git pull` or `git checkout <sha>`).
3. Run drift detection against the new commit:
   ```bash
   ai-audiostudio check-drift
   ```
4. If drift is reported, inspect the exact missing/renamed bindings and update the relevant adapter in `src/ai_audiostudio/audiostudio/operations/` or `src/ai_audiostudio/bridge/`.
5. Re-audit capabilities (`config/audio_studio_capabilities.json` and `docs/audio-studio-capability-matrix.md`) and regenerate `config/upstream_manifest.json`.
6. Run the full verification suite:
   ```bash
   pytest tests/unit tests/contract tests/integration tests/drift tests/e2e_audiostudio -v
   ```
