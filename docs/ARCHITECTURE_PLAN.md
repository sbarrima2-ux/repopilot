# RepoPilot Shared Architecture & Implementation Plan

## 1. System Overview

RepoPilot is a cross-platform (macOS, Linux, Windows) developer tool consisting of:
- **Backend (`backend/repopilot`)**: Python 3.12+ / FastAPI / SQLite / NetworkX / Tree-sitter (+ Python `ast` verification). Performs safe repository ingestion, static parsing, graph construction, Codebase GPS route generation, Contribution Radar discovery, Change Impact & Git commit diffing, and report exports.
- **Frontend (`frontend/`)**: TypeScript / React / Vite / React Flow (`@xyflow/react`). Minimalist graphite/electric-blue workspace with Dark & Light themes, interactive architecture canvas, Codebase GPS mode, Contribution Radar, Change Impact + Commit Diff viewer, Complexity Heatmap, Code Search, and Source Inspector.
- **Unified Distribution**: FastAPI serves the compiled `frontend/dist` bundle directly when running locally (`repopilot serve`), requiring only one running process in production while supporting Vite HMR during development.

## 2. Directory Layout

```text
repopilot/
├── backend/
│   ├── pyproject.toml
│   └── repopilot/
│       ├── __init__.py
│       ├── cli.py                 # CLI: repopilot serve / repopilot analyze
│       ├── config.py              # Safe settings, size limits, optional AI opt-in flag
│       ├── models.py              # Pydantic v2 schemas (shared API contract)
│       ├── storage.py             # SQLite cache (repos, analysis JSON, GPS progress)
│       ├── security.py            # URL validation, zip-slip/symlink guards, secret redaction
│       ├── analyzer/
│       │   ├── ingestion.py       # Local walk & GitHub REST tarball/issues/commits loader
│       │   ├── language.py        # Linguist-inspired language + framework detection
│       │   ├── parsers.py         # Tree-sitter + Python AST (Py/JS/TS Tier 1; Go/Rust/Java/C++ Tier 2)
│       │   ├── resolver.py        # Import resolution (internal_verified, internal_heuristic, external, unresolved)
│       │   ├── graph_engine.py    # NetworkX graph, clusters, cycles, centrality, complexity metrics
│       │   ├── codebase_gps.py    # Codebase GPS landmarks & evidence-backed learning route
│       │   ├── contribution_radar.py # Good first issues, missing docs, untested heuristic, complexity, TODOs
│       │   ├── change_impact.py   # Reverse BFS blast radius with confidence tiers + Git commit diff
│       │   ├── exporter.py        # Markdown, JSON, and Mermaid exporters
│       │   └── pipeline.py        # Orchestrator + background job manager
│       └── api/
│           └── app.py             # FastAPI routes + static SPA mount + security headers
├── frontend/
│   ├── package.json
│   ├── vite.config.ts
│   ├── tsconfig.json
│   └── src/
│       ├── api/client.ts          # Typed REST client
│       ├── types/repopilot.ts     # Shared TypeScript interfaces matching Pydantic models
│       ├── components/            # TopBar, Sidebar, FileTree, SourceInspector, Badges
│       ├── views/                 # Overview, ArchitectureMap, CodebaseGPS, ContributionRadar, ChangeImpact, ComplexityHeatmap, CodeSearch
│       ├── styles/theme.css       # Graphite dark + crisp light CSS variables
│       └── App.tsx
├── examples/                      # Reproducible fixture repositories with known ground-truth graphs
├── tests/                         # Backend pytest (unit, integration, security, accuracy) + Playwright E2E
├── benchmarks/                    # Reproducible benchmark runner & honest recorded metrics
├── docs/                          # Competitive analysis, architecture plan, user/dev docs
├── marketing/                     # Launch posts, growth strategy, sponsorship proposals
└── video/                         # 40s Google Flow / Veo 16:9 & 9:16 production package
```

## 3. Shared REST API Contract

| Endpoint | Method | Purpose |
| :--- | :--- | :--- |
| `/api/health` | GET | Server health, version, active parser engines (`tree-sitter` languages), AI mode |
| `/api/repos` | GET | Recent analyzed repositories from SQLite |
| `/api/repos/analyze` | POST | Analyze local path or public GitHub URL (`{ source_type, source, branch?, force_refresh? }`) |
| `/api/repos/analyze/async` | POST | Start background analysis job for large repositories |
| `/api/jobs/{job_id}` | GET | Poll background job progress & resulting `repo_id` |
| `/api/repos/{repo_id}` | GET / DELETE | Full repository summary/overview or delete cached entry |
| `/api/repos/{repo_id}/tree` | GET | Nested directory tree with LOC, language, and complexity metadata |
| `/api/repos/{repo_id}/graph` | GET | Graph nodes/edges (`mode=files\|clusters`, `cluster`, `language`, `search`, `limit`) |
| `/api/repos/{repo_id}/file` | GET | Safe source preview (`?path=`), symbols, imports, dependents, complexity |
| `/api/repos/{repo_id}/search` | GET | Search files, symbols, and source code lines (`?q=&kind=all\|file\|symbol\|code`) |
| `/api/repos/{repo_id}/gps` | GET | Codebase GPS landmarks, ordered learning route, and saved checkpoint states |
| `/api/repos/{repo_id}/gps/checkpoints/{checkpoint_id}` | PUT | Persist checkpoint `{ completed: bool }` |
| `/api/repos/{repo_id}/radar` | GET | Contribution Radar items, difficulty ranking, and detected project conventions |
| `/api/repos/{repo_id}/heatmap` | GET | File & function complexity hotspots and coupling scores |
| `/api/repos/{repo_id}/impact` | GET | Change Impact blast radius (`?target_type=file\|symbol&target_id=&max_depth=4`) |
| `/api/repos/{repo_id}/commits` | GET | Recent Git commits (when repository has Git history) |
| `/api/repos/{repo_id}/compare` | POST | Compare architecture between `base_ref` and `head_ref` commits |
| `/api/repos/{repo_id}/export` | GET | Export report (`?format=markdown\|json\|mermaid`) |

## 4. Security Invariants (Non-Negotiable)

1. **Zero Code Execution**: Imported repos are read as inert bytes only. Never run `npm`, `pip`, `make`, `python`, or Git hooks (`-c core.hooksPath=/dev/null -c core.fsmonitor=false`).
2. **Strict Input & Path Validation**: Reject path traversal (`..`), symlink escapes outside repository root, non-GitHub hosts/SSRF targets, shell metacharacters, and oversized archives (>150 MB uncompressed, >10,000 files, >1 MB per file).
3. **Credential & Privacy Protection**: Never log or return `GITHUB_TOKEN`; never send repository data to external AI APIs without explicit user opt-in and authorization.
4. **Honest Classification**: Every analysis output explicitly includes `analysis_type` (`verified_static` vs `heuristic` vs `github_issue`).

## 5. Parallel Agent Workstreams

1. **Backend Engineering Agent**: Implements `backend/repopilot/` analysis engine, parsers, graph/GPS/radar/impact modules, SQLite store, FastAPI app, and CLI.
2. **Frontend Engineering Agent**: Implements `frontend/` React + TypeScript + React Flow workspace adhering strictly to the API contract and graphite/electric-blue visual system.
3. **QA & Benchmark Agent**: Builds ground-truth fixture repositories (`examples/`), backend unit/integration/security/accuracy tests, frontend Vitest tests, and real benchmark harness.
4. **Independent Security & Quality Reviewer Agent**: Audits code for security flaws, false claims, UI defects, and edge cases; files actionable findings to fix before release.
5. **Docs, Launch & Video Production Agent**: Authors open-source release docs (`README.md`, `LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, etc.), GitHub workflows/templates, global growth & sponsorship kit, and 40s Google Flow/Veo video production package.
