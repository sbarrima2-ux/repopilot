# Contributing to RepoPilot

Thank you for your interest in contributing to **RepoPilot** ("Understand any codebase"). RepoPilot is a local-first, MIT-licensed open-source developer tool built around deterministic static analysis, security-first repository handling, and transparent evidence.

Whether you are fixing a parser edge case, improving React Flow graph legibility, adding language support, writing ground-truth fixtures, or refining documentation, your contributions are welcome.

---

## Core Engineering Principles

Before opening a pull request, please keep RepoPilot's non-negotiable engineering principles in mind:

1. **Deterministic First, Zero Required AI APIs**: Core features (architecture mapping, dependency resolution, Codebase GPS, Contribution Radar, Change Impact, Complexity Heatmap, and exports) must work offline using deterministic static analysis without requiring external LLM API keys.
2. **Evidence & Honesty by Design**: Every output must explicitly classify its provenance (`verified_static`, `heuristic`, or `github_issue`) and link to real file paths and line numbers. Never present heuristic estimates as verified static facts.
3. **Zero Code Execution on Untrusted Repositories**: Imported repositories are always treated as untrusted, inert data. Never invoke `npm`, `pip`, `make`, `python`, or Git hooks inside analyzed repositories.
4. **Local-First Privacy**: Never send repository contents to external services or expose `GITHUB_TOKEN` in logs, error messages, API payloads, or frontend state.

---

## Ways to Contribute

- **Parser & Import Resolution**: Expand Tier-1 (Python, JavaScript, TypeScript) accuracy or strengthen Tier-2 (Go, Rust, Java, C++) symbol and import extraction.
- **Graph, GPS, Radar & Impact Algorithms**: Improve cluster detection, circular dependency diagnostics, landmark scoring, or blast-radius confidence tiers with ground-truth tests.
- **Frontend UX & Accessibility**: Enhance the graphite/electric-blue React Flow workspace, keyboard navigation, Light/Dark theme parity, and large-graph performance.
- **Fixtures & Benchmarks**: Contribute reproducible fixture repositories in `examples/` with documented expected graphs and accuracy assertions.
- **Documentation & Guides**: Clarify setup steps, edge cases, or language-specific behavior in `docs/`.
- **Issue Triage & Testing**: Reproduce bugs, add minimal failing test cases, and verify fixes across macOS, Linux, and Windows.

---

## Local Development Setup

### Prerequisites

- **Python 3.11+** (3.12 recommended)
- **Node.js 20+** and `npm`
- **Git**

### 1. Fork & Clone

```bash
git clone [INSERT_GITHUB_URL]
cd repopilot
```

### 2. Backend Setup

```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -e ".[treesitter,dev]"
```

Run the backend test suite from the repository root:

```bash
pytest
```

### 3. Frontend Setup

```bash
cd frontend
npm ci
npm test
```

For interactive development, run the FastAPI backend and Vite dev server concurrently (see [docs/DEVELOPER_GUIDE.md](docs/DEVELOPER_GUIDE.md) for detailed commands and architecture notes).

---

## Pull Request Workflow

1. **Check existing issues or open one first** for non-trivial features or architectural changes so maintainers can align on design before you invest significant time.
2. **Create a focused branch** from `main`:
   ```bash
   git checkout -b feat/your-short-topic
   ```
3. **Follow the shared API contract**: If your change modifies backend response models (`backend/repopilot/models.py`), update the corresponding TypeScript types (`frontend/src/types/repopilot.ts`) in the same pull request.
4. **Write tests for every behavioral change**:
   - Parser or graph changes must include unit and/or ground-truth fixture accuracy tests.
   - Ingestion, path handling, or GitHub client changes must include security tests covering traversal, symlinks, SSRF, and secret redaction.
   - Frontend component or view changes should include Vitest tests.
5. **Run all checks locally**:
   ```bash
   pytest
   cd frontend && npm run build && npm test
   ```
6. **Open a Pull Request** using the provided PR template and reference any related issues (e.g., `Fixes #123`).

---

## Commit Message Style

We recommend concise, descriptive commit messages following Conventional Commits:

- `feat(parser): support TypeScript path aliases from tsconfig.json`
- `fix(security): reject nested symlink escapes during tarball extraction`
- `docs(guide): document offline local directory analysis workflow`
- `test(impact): add multi-hop reverse BFS blast radius fixture`

---

## Security Disclosures

Please **do not** report security vulnerabilities through public GitHub issues. Follow our responsible disclosure process in [SECURITY.md](SECURITY.md).

---

## Code of Conduct

Participation in the RepoPilot community is governed by our [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). By contributing, you agree to uphold a welcoming, constructive, and respectful environment.
