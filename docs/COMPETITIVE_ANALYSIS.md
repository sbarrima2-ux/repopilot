# RepoPilot Competitive & Ecosystem Analysis

**Mission:** *Understand any codebase.*
RepoPilot is an independent, permissively licensed (MIT), zero-AI-required open-source developer tool that transforms public GitHub repositories or local directories into deterministic, evidence-backed interactive architecture maps featuring **Codebase GPS**, **Contribution Radar**, and **Change Impact** analysis.

---

## 1. Direct Competitors & Code Intelligence Landscape

| Tool | Primary Purpose | License / Model | Strengths | Underserved Needs & Weaknesses | RepoPilot Differentiation |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **GitHub Code Search** | Hosted regex & symbol search across GitHub repos (`cs.github.com`) | Proprietary (Free tier + paid Team/Enterprise) | Sub-second search, `symbol:`/`path:`/`language:` filters, zero setup | Default branch only; 100-result UI cap; 10 req/min API limit; skips files >384 KB; text-only with no architecture map or onboarding route | Works offline on any local directory or commit; visualizes dependency topology, guided Codebase GPS onboarding, and blast radius |
| **Sourcegraph** | Multi-repo code search & enterprise code intelligence | Proprietary/Enterprise (Zoekt is Apache-2.0; SCIP/Batch Changes require Enterprise) | Org-wide multi-repo search, precise SCIP/LSIF navigation (paid) | Heavy Docker/cluster footprint; precise code intelligence paywalled; complex indexing pipelines | Lightweight single-binary/local install, 100% MIT open-source, zero paywalls, instant single-repo architecture & onboarding maps |
| **GitDiagram** | URL-swap AI generator converting GitHub repos into Mermaid diagrams | MIT core; hosted service rate-limited / BYO OpenAI key | Frictionless URL workflow, clickable GitHub links, MCP export | LLM-driven sampling of README/tree rather than static AST parsing; prone to hallucinations, non-determinism, context truncation, mandatory LLM API | Deterministic static CST/AST analysis first; zero required AI APIs; verifiable file/line evidence for every node, edge, and onboarding step |
| **DeepWiki** | Hosted AI documentation & wiki generator | Proprietary SaaS (free for public repos; private requires Devin org) | Narrative wikis with source citations, auto-indexed public repos | Closed-source SaaS; AI hallucinations; cloud upload required for private code; no deterministic dependency graph or pre-change impact tool | Local-first, open-source, private-code-safe offline analysis; interactive graph canvas, Contribution Radar, and Change Impact with confidence tiers |

---

## 2. Core Libraries, Standards & APIs Evaluated

| Library / API | License | MIT Compatible? | Evaluation & RepoPilot Usage |
| :--- | :--- | :--- | :--- |
| **Tree-sitter** (`tree-sitter`, `tree-sitter-python`, `tree-sitter-javascript`, `tree-sitter-typescript`) | MIT | Yes | Primary error-tolerant CST parser for Python, JS, and TS. Parses untrusted source code safely with zero code execution. |
| **React Flow** (`@xyflow/react`) | MIT | Yes | Primary interactive architecture canvas with custom nodes/edges, pan/zoom, minimap, cluster expansion, and Codebase GPS/Change Impact overlays. |
| **Mermaid** | MIT | Yes | Used as a deterministic static **export format** (`.mmd` / Markdown reports) rather than the primary interactive canvas, avoiding large-graph layout/DOM limits. |
| **D3.js** (`d3-hierarchy` / layout math) | ISC | Yes | Inspiration/primitives for hierarchical heatmap and metric scaling where needed, keeping the frontend lightweight. |
| **GitHub Linguist** | MIT | Yes | Avoided as a Ruby/C runtime dependency (`rugged`/`icu`). Instead, RepoPilot implements a fast pure-Python Linguist-inspired classifier covering extensions, filenames, shebangs, and vendored/generated exclusions. |
| **GitHub REST & GraphQL APIs** | GitHub ToS | Compliant | Uses single-snapshot REST tarball downloads + metadata + `good first issue` lookup with strict rate-limit handling (`X-RateLimit-Remaining`) and optional `GITHUB_TOKEN`. GraphQL is not required for public unauthenticated imports. |
| **FastAPI / Pydantic / NetworkX / SQLite** | MIT / BSD / Public Domain | Yes | Lightweight cross-platform backend, graph algorithms (centrality, cycles, BFS blast radius), and zero-config local persistence. |

---

## 3. Core Strategic Differentiators

1. **Deterministic First, Optional AI Never Required:** All maps, metrics, onboarding routes, and blast-radius graphs come from verifiable static analysis—reproducible, offline-capable, and free of LLM hallucinations or API costs.
2. **Evidence & Honesty by Design:** Every recommendation in Codebase GPS, Contribution Radar, and Change Impact distinguishes **Verified Static Analysis** from **Heuristic Estimates** and links directly to source files and line numbers.
3. **Security-First Untrusted Repo Analysis:** Imported repositories are strictly treated as untrusted data—no scripts, package installs, or Git hooks are ever executed, and archives are guarded against zip-slip, symlink escape, and resource exhaustion.
4. **Contributor-Centric Workflow:** Goes beyond visualization to help developers *act*: learn the codebase (**Codebase GPS**), find realistic tasks (**Contribution Radar**), and check blast radius before editing (**Change Impact**).
