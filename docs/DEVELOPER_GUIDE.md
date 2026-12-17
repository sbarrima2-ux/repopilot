# RepoPilot Developer Guide

This guide explains RepoPilot's system architecture, local development workflow, API contract, testing methodology, and extension points for contributors.

---

## 1. Architecture Overview

RepoPilot is a cross-platform (macOS, Linux, Windows) single-process developer application composed of two cleanly separated layers:

- **Backend (`backend/repopilot/`)**: Python 3.11+ / FastAPI / Pydantic v2 / SQLite / NetworkX / Tree-sitter (+ Python `ast` verification). Handles safe repository ingestion, static parsing, import resolution, graph analytics, Codebase GPS, Contribution Radar, Change Impact, Git commit diffing, and Markdown/JSON/Mermaid exports.
- **Frontend (`frontend/`)**: React 19 / TypeScript / Vite 6 / React Flow (`@xyflow/react`) / Lucide icons / Vitest. Implements the minimalist graphite/electric-blue workspace (Dark & Light themes) consuming the backend REST API.
- **Unified Distribution**: In local production (`repopilot serve`), FastAPI serves both `/api/*` endpoints and the compiled `frontend/dist` SPA bundle from a single process. During development, Vite serves the frontend with HMR and proxies API requests to FastAPI.

### Repository Layout

```text
repopilot/
├── backend/
│   ├── pyproject.toml
│   └── repopilot/
│       ├── __init__.py
│       ├── cli.py                   # CLI entry point (repopilot serve / analyze)
│       ├── config.py                # Settings, size caps, opt-in AI flag (off by default)
│       ├── models.py                # Pydantic v2 shared API schemas
│       ├── storage.py               # SQLite cache (repos, analysis JSON, GPS checkpoints)
│       ├── security.py              # URL validation, traversal/symlink guards, secret redaction
│       ├── analyzer/
│       │   ├── ingestion.py         # Local directory walk & GitHub REST tarball/issues/commits loader
│       │   ├── language.py          # Pure-Python Linguist-inspired language + framework detector
│       │   ├── parsers.py           # Tree-sitter + Python AST parsers (Tier 1 & Tier 2)
│       │   ├── resolver.py          # Import resolver (internal_verified, internal_heuristic, external, unresolved)
│       │   ├── graph_engine.py      # NetworkX graph, clusters, cycles, centrality, complexity
│       │   ├── codebase_gps.py      # Landmarks & ordered onboarding route generator
│       │   ├── contribution_radar.py# Good first issues, missing docs, untested heuristic, hotspots, TODOs
│       │   ├── change_impact.py     # Reverse-BFS blast radius + Git commit diff engine
│       │   ├── exporter.py          # Markdown, JSON, and Mermaid report generators
│       │   └── pipeline.py          # End-to-end orchestrator & async background job runner
│       └── api/
│           └── app.py               # FastAPI router, security headers, static SPA mount
├── frontend/
│   ├── package.json
│   ├── vite.config.ts
│   ├── tsconfig.json
│   └── src/
│       ├── api/client.ts            # Typed REST API client
│       ├── types/repopilot.ts       # TypeScript contracts mirroring backend/repopilot/models.py
│       ├── components/              # TopBar, Sidebar, FileTree, SourceInspector, Badges
│       ├── views/                   # Overview, ArchitectureMap, CodebaseGPS, ContributionRadar,
│       │                            # ChangeImpact, ComplexityHeatmap, CodeSearch
│       ├── styles/theme.css         # Graphite dark + crisp light design tokens
│       └── App.tsx
├── examples/                        # Ground-truth fixture repositories with expected graphs
├── tests/                           # Backend pytest (unit, integration, security, accuracy) & E2E
├── benchmarks/                      # Reproducible benchmark suite & recorded measurements
└── docs/                            # Guides, architecture plan, competitive analysis
```

---

## 2. Local Development Environment

### Backend Setup

```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[treesitter,dev]"
```

Run FastAPI with auto-reload during development:

```bash
uvicorn repopilot.api.app:app --reload --host 127.0.0.1 --port 8000
```

### Frontend Setup

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Vite runs with hot module replacement and forwards `/api` requests to the local FastAPI backend.

### Building the Single-Process Bundle

```bash
cd frontend && npm run build
cd ../backend && repopilot serve
```

---

## 3. Shared REST API Contract

All frontend/backend communication flows through the typed REST contract defined in `backend/repopilot/models.py` and mirrored in `frontend/src/types/repopilot.ts`:

| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `/api/health` | `GET` | Service status, version, active Tree-sitter parsers, AI mode status |
| `/api/repos` | `GET` | List recently analyzed repositories from SQLite |
| `/api/repos/analyze` | `POST` | Synchronous analysis of local path or public GitHub URL (`{ source_type, source, branch?, force_refresh? }`) |
| `/api/repos/analyze/async` | `POST` | Launch background analysis job for large repositories |
| `/api/jobs/{job_id}` | `GET` | Poll job status, progress percentage, and resulting `repo_id` |
| `/api/repos/{repo_id}` | `GET` / `DELETE` | Fetch repository summary/overview or delete cached analysis |
| `/api/repos/{repo_id}/tree` | `GET` | Nested directory tree with LOC, language, and complexity metadata |
| `/api/repos/{repo_id}/graph` | `GET` | Dependency graph (`mode=files\|clusters`, `cluster`, `language`, `search`, `limit`) |
| `/api/repos/{repo_id}/file` | `GET` | Safe source preview (`?path=`), symbols, imports, dependents, complexity |
| `/api/repos/{repo_id}/search` | `GET` | Search across files, symbols, and source lines (`?q=&kind=all\|file\|symbol\|code`) |
| `/api/repos/{repo_id}/gps` | `GET` | Codebase GPS landmarks, ordered onboarding stops, and checkpoint states |
| `/api/repos/{repo_id}/gps/checkpoints/{checkpoint_id}` | `PUT` | Persist checkpoint completion `{ completed: bool }` |
| `/api/repos/{repo_id}/radar` | `GET` | Contribution Radar items, difficulty ranking, and detected conventions |
| `/api/repos/{repo_id}/heatmap` | `GET` | File and function complexity hotspots and coupling scores |
| `/api/repos/{repo_id}/impact` | `GET` | Reverse-BFS blast radius (`?target_type=file\|symbol&target_id=&max_depth=4`) |
| `/api/repos/{repo_id}/commits` | `GET` | Recent Git commits when Git metadata is available |
| `/api/repos/{repo_id}/compare` | `POST` | Compare architecture graphs between `base_ref` and `head_ref` |
| `/api/repos/{repo_id}/export` | `GET` | Export report (`?format=markdown\|json\|mermaid`) |

**Contract Rule**: Any schema change in `models.py` must be accompanied by a synchronized update in `frontend/src/types/repopilot.ts` and updated tests.

---

## 4. Non-Negotiable Security & Integrity Invariants

Every pull request is reviewed against four core invariants:

1. **Zero Code Execution**: Never invoke user code, build scripts, or Git hooks inside analyzed repositories. All Git subprocess calls must pass an argument list (never `shell=True`) with `-c core.hooksPath=/dev/null -c core.fsmonitor=false`.
2. **Boundary & Resource Enforcement**: All ingestion paths must route through `backend/repopilot/security.py` to enforce path-traversal rejection (`..`), symlink-escape checks (`Path.resolve()` containment), GitHub-only URL validation (SSRF prevention), and archive/file caps (150 MB uncompressed, 10,000 files, 1 MB per file).
3. **Secret Hygiene**: `GITHUB_TOKEN` must be redacted from all loggers, exceptions, HTTP responses, SQLite rows, and exported files.
4. **Honest Provenance Tagging**: Every analytical output must declare `analysis_type` (`verified_static`, `heuristic`, or `github_issue`). Never relabel a heuristic as verified static evidence.

---

## 5. Testing & Verification

### Backend Tests (`pytest`)

From the repository root:

```bash
pytest -v
```

Test coverage is structured around four categories:
- **Unit Tests**: Language detection, parser extraction, import resolver edge tiers, graph algorithms, GPS scoring, radar detectors, impact BFS, and exporters.
- **Ground-Truth Accuracy Tests**: Executed against deterministic fixture repositories in `examples/` to verify known edges, circular dependencies, landmarks, and blast-radius sets.
- **Security Tests**: Zip-slip archives, symlink escapes, path traversal queries on `/api/repos/{id}/file`, SSRF URLs, Git hook isolation, and `GITHUB_TOKEN` redaction.
- **API Integration Tests**: End-to-end FastAPI route verification using FastAPI's test client.

### Frontend Build & Unit Tests (`Vitest`)

```bash
cd frontend
npm run build   # Runs TypeScript check (tsc -b) and Vite production bundle
npm test        # Runs Vitest suite once (vitest run)
```

---

## 6. Extending RepoPilot

### Adding or Promoting a Language Parser
1. **Language Classification (`analyzer/language.py`)**: Register file extensions, special filenames, and shebangs, plus vendored/generated exclusion patterns.
2. **Parser Extraction (`analyzer/parsers.py`)**: Add Tree-sitter grammar support (and optional fallback extraction) to emit standardized symbols, imports, exports, and function complexity ranges.
3. **Import Resolution (`analyzer/resolver.py`)**: Implement language-specific relative/module/package resolution rules, strictly classifying edges into `internal_verified`, `internal_heuristic`, `external`, or `unresolved`.
4. **Ground-Truth Fixture (`examples/`)**: Add a small multi-file fixture repository with known imports and circular dependencies, then add accuracy assertions in `tests/`.

### Adding a Contribution Radar Detector
1. Implement the detector function inside `analyzer/contribution_radar.py`.
2. Attach exact `file_path`, line numbers, difficulty rank, clear remediation rationale, and an honest `analysis_type` (`verified_static` or `heuristic`).
3. Add deterministic unit tests verifying both positive detections and zero false positives on clean fixtures.

### Adding a New Export Format
1. Add the formatter in `analyzer/exporter.py` and expose it in `/api/repos/{repo_id}/export`.
2. Ensure exported outputs are deterministic (sorted keys/nodes/edges) so diffs remain clean when committed into repositories.
