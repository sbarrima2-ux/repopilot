---
name: Bug report
about: Report a bug, parsing inaccuracy, UI defect, or unexpected behavior in RepoPilot
title: "[Bug]: "
labels: ["bug", "triage"]
assignees: []
---

## Summary
A clear, concise description of what went wrong.

## Security Check
- [ ] I confirm this is **not** a security vulnerability (security issues must be reported privately per `SECURITY.md`).

## Reproduction Steps
1. Source analyzed (local path / public GitHub repo URL / fixture in `examples/`):
2. Command or UI action taken:
3. Expected behavior:
4. Actual behavior:

## Classification / Evidence Details (if applicable)
If this is an analysis accuracy issue (Architecture Map, Codebase GPS, Contribution Radar, or Change Impact):
- Target file path and line numbers:
- Reported `analysis_type` (`verified_static` / `heuristic` / `github_issue`):
- Expected dependency, symbol, or classification:

## Environment
- **RepoPilot version**: (e.g., `0.1.0` or commit SHA)
- **OS**: (e.g., macOS 15, Ubuntu 24.04, Windows 11)
- **Python version**: (e.g., `3.12.x`)
- **Node.js version** (if building frontend from source):
- **Browser** (if UI issue):
- **Tree-sitter installed?**: Yes / No (check `/api/health`)

## Logs or Screenshots
Paste sanitized logs or screenshots here.
**Reminder:** Please remove any personal tokens or private repository paths before posting.
