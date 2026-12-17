## Summary
Describe what this pull request changes and why.

Closes #(issue number)

## Type of Change
- [ ] Bug fix (non-breaking change fixing an issue)
- [ ] New feature (non-breaking change adding functionality)
- [ ] Security hardening or privacy improvement
- [ ] Parser / graph / analysis accuracy improvement
- [ ] Documentation, examples, or developer tooling
- [ ] Breaking change (explain migration impact below)

## Verification & Testing
Describe the tests you added or ran and include exact commands executed:
- [ ] Backend tests pass (`pytest -v`)
- [ ] Frontend build & tests pass (`cd frontend && npm run build && npm test`)
- [ ] Ground-truth fixture accuracy verified (if parser, resolver, graph, GPS, radar, or impact logic changed)
- [ ] Security tests verified (if ingestion, path handling, Git execution, or GitHub API code changed)

## Security & Integrity Checklist
- [ ] No imported repository code, build scripts, or Git hooks are executed
- [ ] All path/archive operations enforce traversal, symlink, and size/file-count bounds
- [ ] `GITHUB_TOKEN` and sensitive headers are never logged, cached, exported, or returned to the frontend
- [ ] Outputs explicitly distinguish `verified_static`, `heuristic`, and `github_issue` classifications
- [ ] Backend Pydantic models (`backend/repopilot/models.py`) and frontend TypeScript interfaces (`frontend/src/types/repopilot.ts`) remain synchronized (if API changed)

## Screenshots / Recordings (UI Changes Only)
Attach authentic before/after screenshots (Dark and Light themes where relevant).
