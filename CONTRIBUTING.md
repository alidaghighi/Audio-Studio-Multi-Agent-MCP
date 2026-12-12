# Contributing to HeyPuter Audio Studio Multi-Agent MCP

Thank you for contributing! This repository connects AI agents to an **unmodified local installation of HeyPuter Audio Studio** over the Model Context Protocol (MCP). Please follow the engineering, privacy, and zero-modification standards below.

---

## 1. Local Development Setup

```bash
git clone https://github.com/alidaghighi/Audio-Studio-Multi-Agent-MCP.git
cd Audio-Studio-Multi-Agent-MCP
uv sync --extra dev --python 3.12
uv run playwright install chromium
uv run ai-audiostudio install --audio-studio-path "/path/to/everything/src/audio-studio"
```

Run quality gates before opening a pull request:

```bash
uv run ruff check src tests scripts
uv run mypy src/ai_audiostudio
uv run pytest tests/unit tests/contract tests/integration -v
```

If you have a local Audio Studio checkout configured, also run the live drift and E2E suites:

```bash
uv run pytest tests/drift tests/e2e_audiostudio -v
```

---

## 2. Non-Negotiable Repository Rules

1. **Zero Modifications to Upstream Audio Studio:** Never commit patches, forks, or copies of `HeyPuter/everything/src/audio-studio`. All Audio Studio interactions must drive the unmodified app externally.
2. **Zero Personal Paths, Secrets, or Runtime Data in Git:**
   - Never hardcode drive letters, usernames, home directories, or local machine paths in code, tests, scripts, docs, or reports.
   - Always resolve paths dynamically via `ai_audiostudio.platform_paths` and `config/settings.yaml` (gitignored).
   - Never commit `config/settings.yaml`, `.env`, `*.db`, `projects/`, `backups/`, `exports/`, `browser-profile/`, `logs/`, `temp/`, `upstream/`, or `reports/audio_studio_environment.json`.
3. **Paths With Spaces:** Always quote path arguments in PowerShell (`.ps1`), Bash (`.sh`), and Python `subprocess` list calls. Never use `shell=True`.
4. **No Arbitrary Execution Tools:** Never expose arbitrary JavaScript evaluation, shell execution, or OS command execution as an MCP tool. Every operation must be an allowlisted, Pydantic-validated, capability-gated action.
5. **Honest Capability Reporting:** Never stub an unverified operation as working, and never silently substitute FFmpeg when an Audio Studio operation is unsupported. Return `UNSUPPORTED_OPERATION` cleanly.
6. **Headed by Default:** Keep `browser_mode: headed` as the default so users can watch AI edits live, while preserving opt-in `--headless` for CI.

---

## 3. Pull Request Checklist

- [ ] `ruff check src tests scripts` passes with 0 warnings/errors
- [ ] `mypy src/ai_audiostudio` passes with 0 errors
- [ ] `pytest tests/unit tests/contract tests/integration` passes
- [ ] Any new or changed MCP tool has a matching audited entry in `config/audio_studio_capabilities.json` and `docs/audio-studio-capability-matrix.md`
- [ ] Contract test `tests/contract/test_mcp_contract.py` verifies 1:1 tool-to-capability alignment
- [ ] `git status` contains zero local settings, secrets, `.db` files, or personal paths
- [ ] External Audio Studio checkout remains 100% unmodified

---

## 4. Updating the Pinned Upstream Audio Studio Commit

When upstream `HeyPuter/everything` updates `src/audio-studio`:

1. Pull the new commit in your own external `HeyPuter/everything` checkout (never mutated automatically by this tool).
2. Run `ai-audiostudio check-drift` against the updated checkout.
3. Inspect any `UPSTREAM_UI_DRIFT_DETECTED` report listing changed selectors, menu labels, shortcuts, or `window.as` commands.
4. Update the affected adapters in `src/ai_audiostudio/audiostudio/operations/` or `src/ai_audiostudio/bridge/`, and update `config/audio_studio_capabilities.json` and `docs/audio-studio-capability-matrix.md`.
5. Regenerate `config/upstream_manifest.json` from canonical Git `HEAD` blob SHA-256 hashes for `src/audio-studio/**` and `dev/puter-localhost.mjs`.
6. Re-run `pytest tests/drift tests/e2e_audiostudio -v` (both headed and opt-in headless) and update sanitized `reports/COMPATIBILITY_REPORT.md` and `reports/TEST_REPORT.md`.
