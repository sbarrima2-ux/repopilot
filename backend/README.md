# RepoPilot

**Understand any codebase.**

RepoPilot is an independent, MIT-licensed, local-first developer tool that transforms public GitHub repositories or local project directories into deterministic interactive architecture maps—without requiring paid AI APIs or local LLMs.

## Features

- **Tier-1 Static CST/AST Analysis**: Python, JavaScript, TypeScript, JSX, and TSX via Tree-sitter (with Python `ast` fallback).
- **Tier-2 Structural Extraction**: Go, Rust, Java, C, and C++ (explicitly labeled `tier2_structural`).
- **Interactive Architecture Map**: Layered dependency graph with cluster/file views, cycle detection, and source inspection.
- **Codebase GPS**: Evidence-backed onboarding landmarks and persistent learning route checkpoints.
- **Contribution Radar**: Ranked `good first issue` links, missing docs, heuristically untested modules, high-complexity functions, and explicit `TODO`/`FIXME` items.
- **Change Impact & Commit Diff**: Reverse-BFS blast radius with heuristic confidence attenuation and safe `git archive` commit architecture comparison.

## Quick Start

```bash
pip install -e "./backend[treesitter]"
repopilot serve --host 127.0.0.1 --port 8420
```

CLI report export:

```bash
repopilot analyze /path/to/repo --format markdown --output report.md
```

## Supported Versions

- Python **3.11** and **3.12**
- Node.js **22.12+** or **24+** (required only when rebuilding or testing the frontend UI bundle from source)

## License

MIT License.
