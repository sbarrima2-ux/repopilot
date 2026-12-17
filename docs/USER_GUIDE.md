# RepoPilot User Guide

**RepoPilot** (*"Understand any codebase"*) is a local-first, open-source developer tool that transforms local directories or public GitHub repositories into deterministic, evidence-backed interactive architecture maps.

It runs locally with **zero required AI APIs**, never executes imported repository code, and clearly distinguishes verified static analysis from heuristic estimates.

---

## 1. Installation & Quick Start

### Prerequisites
- **Python 3.11+** (3.12 recommended)
- **Node.js 20+** and `npm` (required only when building the frontend from source)

### Install & Launch from Source

```bash
git clone [INSERT_GITHUB_URL]
cd repopilot

# 1. Build the frontend web workspace
cd frontend
npm ci
npm run build
cd ..

# 2. Install the Python backend with Tree-sitter parsers
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[treesitter]"

# 3. Start RepoPilot (serves both the API and the compiled web workspace)
repopilot serve
```

Once running, open the local URL printed by `repopilot serve` (by default `http://127.0.0.1:8000`) in your browser.

### Optional CLI Analysis
You can also trigger headless repository analysis and exports directly from the terminal using the CLI:

```bash
repopilot analyze --help
```

---

## 2. Analyzing a Repository

RepoPilot supports two repository sources from the top bar or welcome screen:

### Option A: Local Directory (100% Offline)
- Enter the absolute path to any local codebase directory on your machine.
- Analysis runs completely offline with zero outbound network requests.
- If the local directory is a Git repository, RepoPilot can also read Git commit history safely (with Git hooks and filesystem monitors disabled) for commit-to-commit architecture comparisons.

### Option B: Public GitHub Repository URL
- Paste a public GitHub repository URL (e.g., `https://github.com/owner/repo`) and optionally choose a branch.
- RepoPilot downloads a single snapshot tarball via the official GitHub REST API, validates all paths and size limits, and analyzes the code locally.
- **Optional Rate-Limit Boost**: To avoid GitHub's unauthenticated REST API rate limits (60 requests/hour), set `GITHUB_TOKEN` in your shell before running `repopilot serve`:
  ```bash
  export GITHUB_TOKEN="ghp_your_token_here"
  repopilot serve
  ```
  `GITHUB_TOKEN` stays strictly in local backend memory and is never logged, cached, exported, or sent to the frontend.

### Safety Limits
To protect your workstation against malformed or oversized archives, RepoPilot enforces built-in bounds:
- Maximum uncompressed archive size: **150 MB**
- Maximum analyzed file count: **10,000 files**
- Maximum single file size: **1 MB**
- Symlinks pointing outside the repository root and `..` traversal paths are automatically rejected.

---

## 3. Workspace Views & Workflows

RepoPilot organizes codebase exploration around seven integrated views accessible from the left sidebar, plus a persistent **File Tree** and **Source Inspector** panel.

### 3.1 Overview
Displays high-level repository intelligence at a glance:
- Detected languages and frameworks (using RepoPilot's Linguist-inspired classifier, excluding vendored/generated assets)
- Total files, lines of code, modules/clusters, verified edges, and circular dependency alerts
- Quick entry points into **Architecture Map**, **Codebase GPS**, **Contribution Radar**, and **Change Impact**

### 3.2 Interactive Architecture Map
Powered by React Flow, the Architecture Map renders real static dependencies extracted from source files:
- **Cluster Mode vs. File Mode**: Start at the high-level module/cluster view for large repositories, then expand specific clusters or switch to file-level nodes.
- **Filtering & Search**: Filter nodes by cluster, language, or search query, and use the minimap to navigate large topologies.
- **Edge Confidence Classification**: Hover or inspect any edge to see whether it is:
  - `internal_verified` — Resolved directly to a repository file via deterministic import analysis
  - `internal_heuristic` — Matched via heuristic path/module inference
  - `external` — Third-party or standard-library dependency
  - `unresolved` — Dynamic or unresolvable import reference
- **Source Inspector**: Click any node to open its safe, read-only source preview along with extracted symbols, outbound imports, inbound dependents, and complexity metrics.

### 3.3 Codebase GPS (Guided Onboarding)
Instead of guessing which file to open first, **Codebase GPS** builds an ordered, evidence-backed onboarding route through the repository:
- Identifies structural **landmarks** (entry points, central orchestrators, shared models/contracts, core services) using graph centrality and entry-point heuristics.
- Explains *why* each stop matters with direct file and line references.
- **Persistent Checkpoints**: Check off stops as you read them—progress is saved automatically in your local SQLite database so you can pick up where you left off.

### 3.4 Contribution Radar
Designed for first-time contributors and maintainers triaging work, **Contribution Radar** surfaces concrete places to contribute, ranked by estimated difficulty:
- **GitHub `good first issue` items** (tagged `github_issue`, fetched when analyzing public GitHub repos)
- **Missing documentation** on high-centrality modules or exported symbols
- **Untested file heuristics** (source modules without matching test files)
- **Complexity hotspots** and **TODO / FIXME markers**
- **Detected Project Conventions**: Highlights test frameworks, linters, CI configs, and contribution guidelines found in the repo.
- Every item carries an explicit provenance badge (`verified_static`, `heuristic`, or `github_issue`) so you always know how the signal was produced.

### 3.5 Change Impact & Git Commit Diff
Before modifying a file or symbol—or when reviewing a commit—open **Change Impact**:
- **Blast Radius Analysis**: Select any file or symbol and choose a traversal depth (up to 4+ hops). RepoPilot runs a reverse breadth-first search (BFS) across the dependency graph to show direct and transitive dependents with explicit confidence tiers.
- **Git Commit Architecture Comparison**: On repositories with Git history, select a `base_ref` and `head_ref` commit to compare added/removed files, new or broken dependency edges, and newly introduced circular dependencies.

### 3.6 Complexity Heatmap
Highlights maintenance hotspots across the repository using file and function complexity metrics, lines of code, and inbound/outbound coupling scores so you can spot tightly coupled bottlenecks immediately.

### 3.7 Code Search
Search instantaneously across **files**, **extracted symbols** (classes, functions, interfaces, exports), and **source lines** (`all`, `file`, `symbol`, `code` filters) and jump directly into the Source Inspector or Architecture Map.

---

## 4. Language Support Tiers

RepoPilot parses source code using Tree-sitter (plus Python's `ast` module for verification):

| Tier | Languages | Capabilities |
| :--- | :--- | :--- |
| **Tier 1 (Full Static Fidelity)** | Python, JavaScript, TypeScript | Full CST/AST symbol extraction, import/export resolution, verified internal edge classification, function-level complexity, and reverse-BFS impact |
| **Tier 2 (Structural Baseline)** | Go, Rust, Java, C++ | File classification, baseline symbol and import extraction, module clustering, heatmap metrics, and code search |

Check `/api/health` at any time to see the active Tree-sitter parsers loaded in your environment.

---

## 5. Exporting Reports & Diagrams

From the toolbar (or via `GET /api/repos/{repo_id}/export`), export deterministic, version-controllable artifacts:
- **Markdown (`markdown`)**: Human-readable architecture summary, landmarks, hotspots, and circular dependencies suitable for PRs or design docs.
- **JSON (`json`)**: Complete structured graph and analysis payload for custom scripts or CI pipelines.
- **Mermaid (`mermaid`)**: Clean `.mmd` dependency graph ready to paste into GitHub READMEs, wikis, or documentation sites.

---

## 6. Themes & Privacy Controls

- **Dark & Light Themes**: Toggle between RepoPilot's signature graphite dark theme and crisp light theme from the top bar.
- **Deleting Cached Data**: Remove any analyzed repository from the sidebar (which calls `DELETE /api/repos/{repo_id}` and clears its local SQLite record).
- For complete data-handling details, read [PRIVACY.md](../PRIVACY.md) and [SECURITY.md](../SECURITY.md).

---

## 7. Troubleshooting

- **GitHub API Rate Limit Reached**: Set an optional `GITHUB_TOKEN` environment variable and restart `repopilot serve`, or clone the repository locally and analyze it offline as a local directory.
- **Repository Exceeds Safety Limits**: Very large monorepos (>10,000 files or >150 MB uncompressed) are capped by default for workstation safety. Analyze a targeted subdirectory locally to inspect a specific service or package.
- **Tree-sitter Grammars Not Active**: Ensure you installed the optional extras with `pip install -e "./backend[treesitter]"` and inspect `GET /api/health` to confirm active parsers.
