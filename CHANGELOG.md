# Changelog

All notable changes to **RepoPilot** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [0.1.1] - Unreleased (Hardening & Distribution Release)

### Fixed
- **Packaging & Distribution**:
  - Replaced invalid `readme = "../README.md"` in `backend/pyproject.toml` with package-local `backend/README.md`, updated to PEP 639 `license = "MIT"`, added `backend/MANIFEST.in`, and bundled compiled frontend SPA assets into `repopilot/_static/` via `scripts/sync_frontend.py`.
  - Verified clean editable (`-e ./backend`), wheel (`.whl`), and source distribution (`.tar.gz`) installations outside the checkout directory (`/tmp`), serving both CLI and bundled UI.
- **Security**:
  - Removed `Authorization` from `httpx.Client` default headers in `ingestion.py`; credentials are now attached per-request strictly for `https://api.github.com` and never forwarded to `codeload.github.com` or `objects.githubusercontent.com`.
  - Enforced `REPOPILOT_ALLOWED_ROOTS` **before** SQLite cache lookup and across every cached read, file preview, search, export, commit diff, list, and delete operation.
  - Added `TrustedHostMiddleware` (DNS-rebinding defense) and non-loopback startup warnings in `repopilot serve`.
  - Streamed `git archive` with a strict uncompressed byte cap in `safe_git_archive_bytes`.
- **Static Analysis & Reporting Honesty**:
  - Fixed Python over-deep relative imports (now `unresolved`), mixed `from pkg import submod, init_sym` resolution, lazy function-body imports, and ambiguous duplicate module names (now labeled `internal_heuristic`).
  - Fixed JS/TS `require(dynamicVar, "literal")` false literal extraction, added nested `tsconfig.json` precedence + `extends` + `baseUrl` support, and skipped `_static` compiled bundles during self-analysis.
  - Corrected accuracy metric reporting from misnamed `false_positive_rate` to **False Discovery Proportion (`FDP = FP / (TP + FP)`)** and disclosed Change Impact confidence / `0.82` attenuation as heuristic prioritization scores.
- **Reliability**:
  - Added per-repository analysis serialization locks, atomic GitHub cache directory swap with rollback, and orphaned GitHub cache cleanup on delete.
  - Added bounded async job queues (`max_queued_jobs`, HTTP `429`), terminal job retention pruning (`max_retained_jobs`), and FastAPI lifespan worker shutdown (`service.close()`).
  - Implemented workspace fingerprinting for automatic stale-cache invalidation on local edits plus stale-on-disk badges in Source Inspector and a Refresh button in TopBar.
- **Frontend Dependencies**:
  - Upgraded `vitest` to `^5.1.2` (Node 22.12+ / 24+), resolving all 3 dev-only `npm audit` advisories (`0` vulnerabilities).

### Added
- Automated Playwright end-to-end browser test suite (`tests/test_browser_e2e.py`) verifying local workflows, keyboard shortcuts, GPS checkpoint persistence across reload, exports, refresh, deletion, narrow layouts, and mocked GitHub import.
- Expanded accuracy, security, and reliability regression suites (`tests/test_accuracy.py`, `tests/test_security.py`, `tests/test_reliability.py`).
- Multi-run warm-up + 5-iteration benchmark harness (`benchmarks/run_benchmarks.py`) and CI artifact verification workflow (`.github/workflows/ci.yml`).

---

## [0.1.0] - Initial Baseline

### Added
- **Local-First Static Analysis Engine (`backend/repopilot`)**: Tree-sitter CST/AST parsing (Py/JS/TS/TSX Tier 1; Go/Rust/Java/C/C++ Tier 2), NetworkX dependency graph engine, Codebase GPS, Contribution Radar, Change Impact + Git Commit Diff, Complexity Heatmap, Code Search, and Markdown/JSON/Mermaid exporters.
- **Developer Workspace (`frontend/`)**: React 19 + TypeScript + React Flow graphite dark/light workspace with all 7 views and Source Inspector.
- **Open-Source Release Package**: Governance files, user/developer docs, growth/sponsorship materials, and 40s Google Flow/Veo promotional video package.
