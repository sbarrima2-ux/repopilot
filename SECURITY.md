# Security Policy

Security is a foundational design invariant of **RepoPilot**, not an afterthought. Because developers use RepoPilot to inspect unfamiliar—and potentially untrusted—repositories, RepoPilot is engineered to treat every imported repository as untrusted inert data.

---

## Intended Security Model (Single-User Local Workspace)

RepoPilot is designed and hardened as a **single-user local developer tool** bound by default to loopback (`127.0.0.1:8420`), **not** as a multi-tenant hosted SaaS platform:

- By default, any user able to reach the bound HTTP interface has the same local filesystem visibility as the OS user running RepoPilot, minus excluded secret files (`.env`, private keys, `.npmrc`, `.pypirc`).
- To restrict which local directories RepoPilot may analyze or serve from its SQLite cache, set `REPOPILOT_ALLOWED_ROOTS` (e.g. `REPOPILOT_ALLOWED_ROOTS=/Users/dev/workspace:/Users/dev/oss`). Restrictions are enforced **before** cache lookup and across **every** cached read, preview, search, export, commit diff, and delete endpoint.
- To defend against DNS-rebinding attacks against loopback, `TrustedHostMiddleware` restricts accepted `Host` headers to `127.0.0.1`, `localhost`, `::1`, and `testserver` by default (configurable via `REPOPILOT_ALLOWED_HOSTS`).
- Binding to non-loopback interfaces (`--host 0.0.0.0`) emits an explicit startup warning; if you expose RepoPilot on a shared network, you must place it behind an authenticated reverse proxy and configure `REPOPILOT_ALLOWED_ROOTS` and `REPOPILOT_ALLOWED_HOSTS`.

---

## Security Architecture & Invariants

### 1. Zero Code Execution on Imported Repositories
- Imported repositories (local directories or GitHub tarballs) are read strictly as **inert text/bytes** for static parsing via Tree-sitter and Python's `ast` module.
- RepoPilot **never** executes repository build scripts, package managers, installers, or test runners (`npm`, `pip`, `make`, `python`, shell scripts, etc.).
- When reading local Git history or archiving commits for comparison, Git is invoked with `shell=False` and explicitly disables repository-controlled hooks, monitors, pagers, attributes, external diffs, and `ext::` protocols (`--no-pager -c core.pager=cat -c core.hooksPath=/dev/null -c core.fsmonitor=false -c core.attributesFile=/dev/null -c diff.external= -c safe.bareRepository=explicit -c protocol.ext.allow=never`).
- Git refs are strictly validated against flag injection (leading `-`, `..`, `@{`, shell metacharacters) and passed before `--`.

### 2. Strict Input, Path, Secret & Archive Validation
- **Path Traversal & Symlink Protection**: All file previews, searches, and archive extractions reject `..` traversal sequences, absolute paths, and symlinks resolving outside the repository root (or outside `REPOPILOT_ALLOWED_ROOTS`).
- **Secret-File Exclusions**: `.env`, `.env.*` (except safe templates `.env.example`, `.env.sample`, `.env.template`, `.env.dist`), `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.jks`, `id_rsa`, `id_ed25519`, `.npmrc`, `.pypirc`, `.netrc`, `credentials.json`, and `service-account.json` are excluded from indexing, search, and source preview.
- **Zip-Slip & Resource Exhaustion Guards**:
  - Tarball extraction streams entries with strict limits: **150 MB** uncompressed total, **10,000** files (plus directory/entry caps), **1 MB** per file, and outright rejection of symlinks, hardlinks, device nodes, and FIFOs.
  - `git archive` streaming enforces the same uncompressed byte cap and terminates the subprocess if exceeded.
  - Async background job submission enforces bounded concurrency (`REPOPILOT_MAX_CONCURRENT_JOBS=2`), queue depth (`REPOPILOT_MAX_QUEUED_JOBS=16`), and completed-job retention (`REPOPILOT_MAX_RETAINED_JOBS=100`).

### 3. Credential Isolation & Anti-SSRF Redirect Controls
- **Zero Required AI APIs**: Core analysis runs 100% locally without transmitting code to external AI APIs.
- **Per-Host `REPOPILOT_GITHUB_TOKEN` Scoping**: Credentials are **never** placed in `httpx.Client` default headers. `Authorization: Bearer <token>` is attached per-request **only** to `https://api.github.com`. Redirects to `codeload.github.com` or `objects.githubusercontent.com` never receive the `Authorization` header.
- **Redirect Allowlist**: Automatic redirects are disabled (`follow_redirects=False`); a bounded 3-hop redirect loop allows **only** `https://` URLs targeting `api.github.com`, `codeload.github.com`, `github.com`, or `objects.githubusercontent.com`. All other hosts, `http://`, and private/metadata IPs are rejected before dispatch.
- **Redaction**: Tokens matching `ghp_`, `github_pat_`, `Bearer`, or `sk-` patterns are scrubbed from error responses and CLI output.

### 4. Web & API Hardening
- Every response includes `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Permissions-Policy`.
- Export `Content-Disposition` filenames are strictly allowlist-sanitized (`[A-Za-z0-9._-]`).
- External GitHub issue URLs are validated to begin with `https://github.com/` on both backend and frontend.

---

## Supported Versions

| Version | Supported |
| :--- | :--- |
| `0.1.x` (latest) | Yes |
| `< 0.1.0` | No |

---

## Reporting a Vulnerability

**Please do not report security vulnerabilities via public GitHub issues, discussions, or pull requests.**

Report privately through:
1. **GitHub Private Vulnerability Reporting** (once published): `[INSERT_GITHUB_URL]/security/advisories/new`
2. **Direct Security Contact**: `[INSERT_SECURITY_EMAIL]`

### Response Timeline
- **Acknowledgement**: Within **72 hours**.
- **Triage & Assessment**: Within **7 days**.
- **Fix & Coordinated Disclosure**: Security advisory published with fix and reporter credit (unless anonymity is requested).
