# RepoPilot Roadmap

RepoPilot's mission is to help developers **understand any codebase** quickly, safely, and deterministically—without mandatory AI APIs or cloud lock-in.

This roadmap outlines our planned milestones. Priorities evolve based on community feedback and open-source contributor proposals; open an issue using our Feature Request template to suggest or champion an item.

---

## v0.1 — Foundation & Public Open-Source Release (Current)

- [x] Local-first FastAPI + SQLite + NetworkX analysis engine with zero code execution on untrusted repos
- [x] Tier-1 CST/AST parsing for Python, JavaScript, and TypeScript; Tier-2 baseline for Go, Rust, Java, and C++
- [x] Interactive React Flow Architecture Map (file and cluster modes), Source Inspector, and Code Search
- [x] Codebase GPS with evidence-backed onboarding routes and persisted checkpoints
- [x] Contribution Radar with explicit `verified_static` / `heuristic` / `github_issue` tagging
- [x] Change Impact reverse-BFS blast radius and Git commit-to-commit architecture diff
- [x] Complexity Heatmap and Markdown / JSON / Mermaid report exports
- [x] Dark & Light themes, single-process `repopilot serve` distribution, and CLI analysis

---

## v0.2 — Deeper Language Fidelity & Monorepo Ergonomics

- [ ] **Expanded Tier-1 Parsers**: Promote Go and Rust to full Tier-1 Tree-sitter symbol, module, and call-graph fidelity (`go.mod` workspace and Cargo crate resolution).
- [ ] **TypeScript & Python Resolver Enhancements**: First-class `tsconfig.json` `paths` aliases, workspace package resolution (`pnpm`/`npm`/`yarn` workspaces), and Python `pyproject.toml` namespace packages.
- [ ] **Large Monorepo Virtualization**: Progressive subgraph streaming and edge bundling for repositories approaching 10,000+ files.
- [ ] **Saved Views & Shareable Annotations**: Exportable static HTML/SVG architecture snapshots and custom Codebase GPS tour definitions (`repopilot.tour.json`) that maintainers can commit directly into their repositories.

---

## v0.3 — IDE & Developer Workflow Integrations

- [ ] **VS Code & JetBrains Companion Extensions**: Jump directly from any Architecture Map node, Codebase GPS stop, or Change Impact item to the exact file and line in your local editor.
- [ ] **GitHub Action for PR Change Impact**: Post deterministic blast-radius and architecture-delta summaries (including newly introduced circular dependencies) directly on Pull Requests—100% locally in GitHub Actions runners with zero external SaaS calls.
- [ ] **Optional Local-Only AI Narratives (Strict Opt-In)**: Support connecting to a user-configured local model endpoint (e.g., Ollama) for plain-language summaries layered *on top of* verified static facts—never required, never enabled by default, and clearly separated from deterministic evidence.

---

## v0.4 & Beyond — Cross-Language Call Graphs & Community Ecosystem

- [ ] **Tier-1 Java, C++, C#, and Ruby Support**: Full Tree-sitter grammar plugins and build-manifest resolvers.
- [ ] **Plugin API for Custom Analyzers**: Allow teams and communities to register domain-specific architecture rules (e.g., layered architecture boundaries, framework route extractors, or custom Contribution Radar checks).
- [ ] **Multi-Repo Workspace Mapping**: Visualize service-to-service API/schema contracts across related local repositories without requiring enterprise infrastructure.

---

## How to Influence the Roadmap

- **Upvote or comment** on open issues labeled `enhancement` at `[INSERT_GITHUB_URL]/issues`.
- **Propose a language parser or analyzer plugin** by opening a feature request or RFC issue.
- **Contribute ground-truth fixtures** for real-world patterns in your language ecosystem.
