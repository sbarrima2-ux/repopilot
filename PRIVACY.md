# Privacy Policy & Data Handling

**RepoPilot** is designed from first principles as a **local-first, privacy-respecting developer tool**. Your source code belongs to you.

---

## Summary of Privacy Guarantees

- **Zero Telemetry or Analytics**: RepoPilot contains no telemetry, crash-reporting beacons, usage tracking, or third-party analytics scripts.
- **Zero Required AI APIs**: Core static analysis, architecture mapping, Codebase GPS, Contribution Radar, Change Impact, Complexity Heatmap, and exports run 100% locally on your machine with no external AI calls.
- **Private Repositories Stay Local**: RepoPilot never uploads or transmits private repositories or local source code to external AI services or third-party servers without explicit user opt-in and authorization.
- **No Credential Leakage**: Optional credentials such as `GITHUB_TOKEN` are never logged, exposed to the frontend, or written into exported reports.

---

## What Data RepoPilot Accesses and Where It Goes

### 1. Local Directory Analysis (100% Offline)
When you analyze a local repository path:
- RepoPilot reads files directly from your local filesystem as inert text/bytes.
- **Zero network requests** are made during analysis.
- Parsed metadata, dependency graphs, and Codebase GPS checkpoint states are stored exclusively in a local SQLite database on your machine.

### 2. Public GitHub Repository Analysis (Optional Network Fetch)
When you explicitly provide a public GitHub URL (e.g., `https://github.com/owner/repo`):
- RepoPilot makes direct HTTPS requests **only** to GitHub's official REST API (`api.github.com` / `github.com`) to fetch repository metadata, a single archive tarball snapshot, and optionally public `good first issue` metadata and commit metadata.
- The downloaded snapshot is unpacked safely into a local temporary/cache directory with strict size, file-count, and symlink guards, then analyzed locally.
- RepoPilot does **not** proxy requests through any RepoPilot-operated cloud backend.

### 3. Optional `GITHUB_TOKEN` Handling
- Providing a `GITHUB_TOKEN` environment variable is optional and only used to raise GitHub's public API rate limits (or access repositories you explicitly authorize with that token).
- `GITHUB_TOKEN` is read solely by the local Python backend process to attach an `Authorization` header to official GitHub API calls.
- `GITHUB_TOKEN` is **never**:
  - Written to application logs or stack traces
  - Stored in the SQLite cache or exported JSON/Markdown/Mermaid files
  - Returned by any FastAPI endpoint or exposed to the React frontend

### 4. Optional AI Features (Disabled by Default)
- RepoPilot requires **no** AI API keys to function.
- Any future or optional AI-assisted explanation mode is strictly **opt-in**, disabled by default, and clearly surfaced in `/api/health` and the UI. RepoPilot will never transmit source code to any external AI provider without explicit user configuration and authorization.

---

## Local Storage & Deletion

RepoPilot stores cached repository analyses and Codebase GPS checkpoint progress in a local SQLite database on your machine.

You have complete control over your local data:
- **Delete a single analyzed repository**: Use the delete action in the RepoPilot UI or call `DELETE /api/repos/{repo_id}`.
- **Clear all local data**: Stop RepoPilot and remove its local SQLite database and cache directory from your machine.

---

## Questions & Concerns

If you believe you have found a privacy issue or unintended data disclosure (such as a credential appearing in logs or an unexpected outbound network call), please report it privately following [SECURITY.md](SECURITY.md).
