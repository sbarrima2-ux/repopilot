# RepoPilot Architecture

RepoPilot is designed around four engineering principles:
1. **Deterministic Static Analysis First** — core features require zero AI APIs or local LLMs.
2. **Evidence & Honesty** — every output separates `verified_static`, `heuristic`, `tier2_structural`, and `github_issue` signals.
3. **Untrusted-Input Safety** — imported code is treated as inert bytes; no build scripts or Git hooks are ever executed.
4. **Ordinary Hardware Performance** — single-process local runtime using SQLite, NetworkX, Tree-sitter, and lazy graph clustering.

---

## High-Level System Diagram

```mermaid
flowchart LR
  subgraph UI["Frontend Workspace (React + TypeScript + React Flow)"]
    ImportBar["GitHub URL / Local Path Input"]
    ArchMap["Architecture Map (Clusters / Files)"]
    GPS["Codebase GPS"]
    Radar["Contribution Radar"]
    Impact["Change Impact & Commit Diff"]
    Heatmap["Complexity Heatmap & Code Search"]
  end

  subgraph API["FastAPI Backend (backend/repopilot)"]
    Routes["REST API + Static SPA + Security Headers"]
    Sec["Security Guardrails (URL, Path, Tar, Git, Redaction)"]
    Ingest["Ingestion (Local Walk + GitHub REST Tarball/Issues)"]
    Parse["Tree-sitter 0.27 (Py/JS/TS/TSX) + Tier-2 Structural"]
    Resolve["Import Resolver (Relative, src/, tsconfig paths)"]
    Graph["NetworkX Graph Engine (Layers, Cycles, Centrality)"]
    Modules["GPS + Contribution Radar + Change Impact + Exporter"]
    Store["SQLite Cache (WAL mode + GPS Progress)"]
  end

  ImportBar --> Routes
  ArchMap --> Routes
  GPS --> Routes
  Radar --> Routes
  Impact --> Routes
  Heatmap --> Routes
  Routes --> Sec --> Ingest --> Parse --> Resolve --> Graph --> Modules --> Store
```

---

## Static Analysis Pipeline

1. **Ingestion (`repopilot/analyzer/ingestion.py`)**
   - **Local directories**: Walks filesystem with symlink-escape protection, `.gitignore`/vendored/binary/secret-file filtering (`.env`, `*.pem`, `*.key`, `node_modules`, `dist`, lockfiles), and bounded file count (`10,000`) & file size (`1 MB`).
   - **Public GitHub repositories**: Validates strict `https://github.com/<owner>/<repo>` URLs, fetches metadata via GitHub REST API, streams tarballs through an anti-SSRF redirect allowlist (`api.github.com`, `codeload.github.com`, `github.com`, `objects.githubusercontent.com`), extracts safely via `safe_extract_tarball`, and performs best-effort lookup of open `good first issue` / `help wanted` issues.
2. **Language & Framework Detection (`repopilot/analyzer/language.py`)**
   - Pure-Python Linguist-inspired classifier using extensions, exact filenames, and shebang lines.
   - Evidence-backed framework detection from manifests (`package.json`, `pyproject.toml`, `requirements.txt`, `go.mod`, `Cargo.toml`) and imports.
3. **CST/AST Parsing (`repopilot/analyzer/parsers.py`)**
   - **Tier 1 (`verified_static`)**: Real `tree-sitter` 0.27 bindings for Python, JavaScript, TypeScript, and TSX (plus Python stdlib `ast` fallback). Extracts functions, async functions, classes, methods, React components, interfaces, types, imports, calls, docstrings/JSDoc, cyclomatic complexity, and `TODO`/`FIXME`/`HACK` comments.
   - **Tier 2 (`tier2_structural`)**: Bounded non-backtracking regex structural extraction for Go, Rust, Java, C, and C++.
4. **Import Resolution (`repopilot/analyzer/resolver.py`)**
   - Resolves Python relative/absolute imports across root, `src/`, and `backend/` package layouts, plus `__init__.py` packages.
   - Resolves JS/TS relative imports, extension/index probing, TypeScript ESM `.js` -> `.ts`/`.tsx` mapping, and `tsconfig.json` / `jsconfig.json` path aliases.
   - Assigns explicit resolution tiers: `internal_verified` (`1.0`), `internal_heuristic` (`0.6`), `external`, or `unresolved`.
5. **Graph Engine (`repopilot/analyzer/graph_engine.py`)**
   - Builds a NetworkX `DiGraph`, assigns architectural layers (`Entry Point`, `API / Routes`, `UI / Components`, `Core / Services`, `Data / Models`, `Config`, `Tests`, `Docs`) and directory clusters, computes fan-in/fan-out/PageRank, runs bounded SCC-filtered simple cycle detection (capped at 20), and generates deterministic layered coordinates.
   - Supports lazy filtering (`mode=files|clusters`, `cluster`, `layer`, `language`, `search`, `hide_tests`, `limit`) applied **before** truncation.
6. **Signature Innovations**
   - **Codebase GPS (`codebase_gps.py`)**: Identifies 6 architectural landmarks with real source-line snippets and produces a 6–10 step onboarding route with SQLite-persisted checkpoint progress.
   - **Contribution Radar (`contribution_radar.py`)**: Ranks GitHub `good first issue` items, missing docstrings, heuristically untested core modules (with explicit non-bug disclaimer), high-complexity functions, `TODO`/`FIXME` comments, and project conventions.
   - **Change Impact (`change_impact.py`)**: Reverse BFS over the dependency graph with linear per-hop confidence attenuation (`0.82` per additional hop), heuristic/Tier-2 taint propagation, symbol-level prioritization (`0.95` when a dependent explicitly imports/calls the symbol vs. `0.70` heuristic file-level import), affected test discovery, and safe `git archive`-based commit-to-commit architecture comparison.

---

## Security Architecture

- **Read-Only Git Execution**: All Git commands execute with `shell=False`, `--no-pager`, `-c core.hooksPath=/dev/null`, `-c core.fsmonitor=false`, `-c core.attributesFile=/dev/null`, `-c diff.external=`, `-c safe.bareRepository=explicit`, `-c protocol.ext.allow=never`, and strict ref validation rejecting leading `-` flags.
- **Secret Isolation**: Secret files (`.env`, `.env.*` except example templates, private keys, `.npmrc`, `.pypirc`) are excluded from indexing and file preview. `REPOPILOT_GITHUB_TOKEN` is backend-only, excluded from `repr`, redacted from errors, and stripped on cross-host redirects.
- **HTTP Hardening**: Security headers middleware attaches `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Permissions-Policy`.
- **Optional Workspace Restriction**: Set `REPOPILOT_ALLOWED_ROOTS` to restrict local directory analysis to specific approved parent directories.
