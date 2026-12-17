"""Safe repository ingestion for local directories and public GitHub repositories."""

from __future__ import annotations

import os
import re
import uuid
from urllib.parse import urljoin, urlparse
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import httpx

from repopilot.analyzer.language import is_binary_bytes, should_skip_dir, should_skip_file
from repopilot.config import Settings
from repopilot.models import CommitInfo
from repopilot.security import (
    SecurityValidationError,
    redact_secrets,
    safe_extract_tarball,
    safe_git_command,
    validate_git_ref,
    validate_github_url,
    validate_local_path,
)


class RepoNotFoundError(Exception):
    """Raised when a requested GitHub repository or branch cannot be found (HTTP 404)."""


class GitHubRateLimitError(Exception):
    """Raised when GitHub REST API rate limits a request (HTTP 403/429)."""


class UpstreamNetworkError(Exception):
    """Raised when an upstream network or HTTP failure occurs."""


@dataclass
class IngestedRepo:
    """Loaded repository files and metadata ready for static analysis."""

    name: str
    source_type: Literal["local", "github"]
    source: str
    local_root: Path
    branch: str | None = None
    commit_sha: str | None = None
    is_git_repo: bool = False
    github_url: str | None = None
    files: dict[str, tuple[int, str]] = field(default_factory=dict)
    skipped_files: int = 0
    warnings: list[str] = field(default_factory=list)
    github_issues: list[dict[str, Any]] = field(default_factory=list)
    github_commits: list[CommitInfo] = field(default_factory=list)


def walk_local_directory(
    repo_root: Path,
    settings: Settings,
) -> tuple[dict[str, tuple[int, str]], int, list[str]]:
    """Safely walk a local directory, skipping vendored, binary, oversized, and escaping symlink files."""
    root_real = Path(os.path.realpath(repo_root))
    files: dict[str, tuple[int, str]] = {}
    skipped = 0
    warnings: list[str] = []
    oversized_count = 0
    symlink_skip_count = 0
    total_bytes = 0
    hit_file_cap = False
    hit_byte_cap = False

    for dirpath, dirnames, filenames in os.walk(root_real, topdown=True, followlinks=False):
        current_dir = Path(dirpath)
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if should_skip_dir(d):
                continue
            cand = current_dir / d
            if cand.is_symlink():
                symlink_skip_count += 1
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            full_path = current_dir / fname
            if full_path.is_symlink():
                # Verify symlink target does not escape root; skip escaping symlinks
                resolved = Path(os.path.realpath(full_path))
                try:
                    resolved.relative_to(root_real)
                except ValueError:
                    symlink_skip_count += 1
                    skipped += 1
                    continue
                # Even internal symlinks are skipped to avoid duplicate indexing
                skipped += 1
                continue

            try:
                rel_posix = full_path.relative_to(root_real).as_posix()
            except ValueError:
                skipped += 1
                continue

            if should_skip_file(rel_posix):
                skipped += 1
                continue

            try:
                stat = full_path.stat()
            except OSError:
                skipped += 1
                continue

            size_bytes = stat.st_size
            if size_bytes > settings.max_file_bytes:
                oversized_count += 1
                skipped += 1
                continue

            if len(files) >= settings.max_files:
                hit_file_cap = True
                skipped += 1
                continue

            if total_bytes + size_bytes > settings.max_archive_bytes:
                hit_byte_cap = True
                skipped += 1
                continue

            try:
                raw = full_path.read_bytes()
            except OSError:
                skipped += 1
                continue

            if is_binary_bytes(raw):
                skipped += 1
                continue

            text = raw.decode("utf-8", errors="replace")
            files[rel_posix] = (size_bytes, text)
            total_bytes += size_bytes

    if oversized_count > 0:
        warnings.append(
            f"Skipped {oversized_count} file(s) exceeding single-file size limit ({settings.max_file_bytes // 1024} KB)."
        )
    if symlink_skip_count > 0:
        warnings.append(f"Skipped {symlink_skip_count} symlink(s) for path-escape safety.")
    if hit_file_cap:
        warnings.append(f"Repository exceeded max_files limit ({settings.max_files}); remaining files were skipped.")
    if hit_byte_cap:
        warnings.append("Repository exceeded total size budget; remaining files were skipped.")

    return files, skipped, warnings


def ingest_local_repo(path_str: str, settings: Settings) -> IngestedRepo:
    """Load a local directory repository safely without executing any hooks or scripts."""
    repo_root = validate_local_path(path_str, allowed_roots=settings.allowed_roots)
    files, skipped, warnings = walk_local_directory(repo_root, settings)

    is_git = (repo_root / ".git").exists()
    branch: str | None = None
    commit_sha: str | None = None

    if is_git:
        br_proc = safe_git_command(["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root, timeout=10)
        if br_proc.returncode == 0 and br_proc.stdout.strip():
            branch = br_proc.stdout.strip()
        sha_proc = safe_git_command(["rev-parse", "HEAD"], cwd=repo_root, timeout=10)
        if sha_proc.returncode == 0 and sha_proc.stdout.strip():
            commit_sha = sha_proc.stdout.strip()

    return IngestedRepo(
        name=repo_root.name,
        source_type="local",
        source=str(repo_root),
        local_root=repo_root,
        branch=branch,
        commit_sha=commit_sha,
        is_git_repo=is_git,
        github_url=None,
        files=files,
        skipped_files=skipped,
        warnings=warnings,
    )


_AUTH_AUTHORIZED_HOSTS: frozenset[str] = frozenset({"api.github.com"})


def _base_github_headers() -> dict[str, str]:
    """Headers safe to send to any allowlisted GitHub host (never includes credentials)."""
    return {
        "Accept": "application/vnd.github+json",
        "User-Agent": "RepoPilot/0.1.1",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _headers_for_url(url: str, settings: Settings) -> dict[str, str]:
    """Attach Authorization ONLY to explicitly authorized HTTPS GitHub API hosts."""
    headers = _base_github_headers()
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if settings.github_token and parsed.scheme == "https" and host in _AUTH_AUTHORIZED_HOSTS:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    return headers


_ALLOWED_GITHUB_HOSTS: frozenset[str] = frozenset(
    {
        "api.github.com",
        "codeload.github.com",
        "github.com",
        "objects.githubusercontent.com",
    }
)


def _validate_github_redirect(current_url: str, location: str) -> str:
    resolved = urljoin(current_url, location)
    parsed = urlparse(resolved)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in _ALLOWED_GITHUB_HOSTS:
        raise SecurityValidationError(
            f"Blocked unsafe GitHub redirect target: {parsed.scheme}://{host}"
        )
    return resolved


def _check_github_status(resp: httpx.Response, context: str) -> None:
    if resp.status_code == 404:
        raise RepoNotFoundError(f"GitHub resource not found ({context}). Verify the repository is public and exists.")
    if resp.status_code in (403, 429):
        remaining = resp.headers.get("X-RateLimit-Remaining")
        reset = resp.headers.get("X-RateLimit-Reset")
        body_lower = ""
        try:
            resp.read()
            body_lower = resp.text[:4096].lower()
        except Exception:
            body_lower = ""
        if resp.status_code == 429 or remaining == "0" or "rate limit" in body_lower:
            hint = "Set REPOPILOT_GITHUB_TOKEN to increase GitHub API rate limits."
            reset_note = f" (reset epoch: {reset})" if reset else ""
            raise GitHubRateLimitError(f"GitHub API rate limit exceeded{reset_note}. {hint}")
        raise UpstreamNetworkError(f"GitHub API returned HTTP {resp.status_code} while accessing {context}.")
    if resp.status_code >= 400:
        raise UpstreamNetworkError(f"GitHub API returned HTTP {resp.status_code} while accessing {context}.")


def _download_github_tarball(
    client: httpx.Client,
    tar_url: str,
    settings: Settings,
    context: str,
    max_bytes: int,
) -> bytes:
    """Stream GitHub tarball while strictly validating redirects and isolating credentials."""
    current_url = tar_url
    for _ in range(4):
        req_headers = _headers_for_url(current_url, settings)
        with client.stream("GET", current_url, headers=req_headers) as tar_resp:
            if tar_resp.status_code in (301, 302, 303, 307, 308):
                loc = tar_resp.headers.get("Location")
                if not loc:
                    raise UpstreamNetworkError(f"GitHub redirect missing Location header for {context}.")
                current_url = _validate_github_redirect(current_url, loc)
                continue
            _check_github_status(tar_resp, context)
            chunks: list[bytes] = []
            downloaded = 0
            for chunk in tar_resp.iter_bytes(chunk_size=65536):
                downloaded += len(chunk)
                if downloaded > max_bytes:
                    raise SecurityValidationError(
                        f"GitHub archive download exceeds size limit ({max_bytes} bytes)."
                    )
                chunks.append(chunk)
            return b"".join(chunks)
    raise UpstreamNetworkError(f"Too many redirects while downloading {context}.")


def _github_get_json_safe(
    client: httpx.Client,
    url: str,
    settings: Settings,
    context: str,
) -> httpx.Response:
    """Perform a bounded GET with redirect host validation and per-host credential scoping."""
    current_url = url
    for _ in range(4):
        resp = client.get(current_url, headers=_headers_for_url(current_url, settings))
        if resp.status_code in (301, 302, 303, 307, 308):
            loc = resp.headers.get("Location")
            if not loc:
                raise UpstreamNetworkError(f"GitHub redirect missing Location header for {context}.")
            current_url = _validate_github_redirect(current_url, loc)
            continue
        _check_github_status(resp, context)
        return resp
    raise UpstreamNetworkError(f"Too many redirects while accessing {context}.")


def ingest_github_repo(
    url: str,
    branch: str | None,
    settings: Settings,
) -> IngestedRepo:
    """Safely download and extract a public GitHub repository tarball via GitHub REST API."""
    owner, repo = validate_github_url(url)
    canonical_url = f"https://github.com/{owner}/{repo}"
    if branch is not None and branch.strip():
        target_branch = validate_git_ref(branch.strip())
    else:
        target_branch = None

    settings.ensure_dirs()
    warnings: list[str] = []

    try:
        # IMPORTANT: Never attach Authorization to httpx.Client default headers;
        # credentials are attached per-request ONLY for explicitly authorized hosts.
        with httpx.Client(
            timeout=settings.http_timeout_seconds,
            follow_redirects=False,
        ) as client:
            meta_url = f"https://api.github.com/repos/{owner}/{repo}"
            meta_resp = _github_get_json_safe(client, meta_url, settings, f"{owner}/{repo}")
            meta = meta_resp.json()

            resolved_branch = target_branch or str(meta.get("default_branch") or "main")
            resolved_branch = validate_git_ref(resolved_branch)

            # Stream tarball with strict redirect host allowlist and size cap
            tar_url = f"https://api.github.com/repos/{owner}/{repo}/tarball/{resolved_branch}"
            tar_bytes = _download_github_tarball(
                client=client,
                tar_url=tar_url,
                settings=settings,
                context=f"{owner}/{repo}@{resolved_branch} tarball",
                max_bytes=settings.max_archive_bytes,
            )

            # Best-effort fetch open good first issues / help wanted issues
            gh_issues = _fetch_github_issues_best_effort(client, owner, repo, settings)
            gh_commits, latest_sha = _fetch_github_commits_best_effort(
                client, owner, repo, resolved_branch, settings
            )

    except (SecurityValidationError, RepoNotFoundError, GitHubRateLimitError, UpstreamNetworkError):
        raise
    except httpx.HTTPError as exc:
        raise UpstreamNetworkError(redact_secrets(f"Network error contacting GitHub: {exc}")) from exc

    safe_slug = re.sub(r"[^A-Za-z0-9._-]", "_", f"{owner}__{repo}__{resolved_branch}")
    gh_cache_root = settings.cache_dir / "github"
    gh_cache_root.mkdir(parents=True, exist_ok=True)
    dest_dir = gh_cache_root / safe_slug
    tmp_dir = gh_cache_root / f".tmp_{safe_slug}_{uuid.uuid4().hex[:10]}"
    backup_dir = gh_cache_root / f".old_{safe_slug}_{uuid.uuid4().hex[:10]}"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir, ignore_errors=True)

    swapped_old = False
    try:
        safe_extract_tarball(
            tar_bytes=tar_bytes,
            dest_dir=tmp_dir,
            max_files=settings.max_files,
            max_total_bytes=settings.max_archive_bytes,
            max_file_bytes=settings.max_file_bytes,
            strip_top_level=True,
        )
        if dest_dir.exists():
            shutil.move(str(dest_dir), str(backup_dir))
            swapped_old = True
        shutil.move(str(tmp_dir), str(dest_dir))
        if swapped_old and backup_dir.exists():
            shutil.rmtree(backup_dir, ignore_errors=True)
    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        if swapped_old and not dest_dir.exists() and backup_dir.exists():
            shutil.move(str(backup_dir), str(dest_dir))
        raise

    files, skipped, walk_warnings = walk_local_directory(dest_dir, settings)
    warnings.extend(walk_warnings)

    return IngestedRepo(
        name=f"{owner}/{repo}",
        source_type="github",
        source=canonical_url,
        local_root=dest_dir,
        branch=resolved_branch,
        commit_sha=latest_sha,
        is_git_repo=False,
        github_url=canonical_url,
        files=files,
        skipped_files=skipped,
        warnings=warnings,
        github_issues=gh_issues,
        github_commits=gh_commits,
    )


def _fetch_github_issues_best_effort(
    client: httpx.Client,
    owner: str,
    repo: str,
    settings: Settings,
) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    seen_numbers: set[int] = set()
    issues_url = f"https://api.github.com/repos/{owner}/{repo}/issues"
    for label in ("good first issue", "help wanted"):
        if len(collected) >= 15:
            break
        try:
            resp = client.get(
                issues_url,
                params={"state": "open", "labels": label, "per_page": 10},
                headers=_headers_for_url(issues_url, settings),
            )
            if resp.status_code != 200:
                continue
            items = resp.json()
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict) or "pull_request" in item:
                    continue
                num = item.get("number")
                if isinstance(num, int) and num in seen_numbers:
                    continue
                if isinstance(num, int):
                    seen_numbers.add(num)
                raw_html_url = str(item.get("html_url") or "")
                safe_html_url = raw_html_url if raw_html_url.startswith("https://github.com/") else ""
                collected.append(
                    {
                        "number": num,
                        "title": str(item.get("title") or ""),
                        "html_url": safe_html_url,
                        "labels": [
                            str(lb.get("name"))
                            for lb in (item.get("labels") or [])
                            if isinstance(lb, dict) and lb.get("name")
                        ],
                    }
                )
                if len(collected) >= 15:
                    break
        except Exception:
            continue
    return collected


def _fetch_github_commits_best_effort(
    client: httpx.Client,
    owner: str,
    repo: str,
    branch: str,
    settings: Settings,
) -> tuple[list[CommitInfo], str | None]:
    commits: list[CommitInfo] = []
    latest_sha: str | None = None
    commits_url = f"https://api.github.com/repos/{owner}/{repo}/commits"
    try:
        resp = client.get(
            commits_url,
            params={"sha": branch, "per_page": 15},
            headers=_headers_for_url(commits_url, settings),
        )
        if resp.status_code != 200:
            return commits, latest_sha
        items = resp.json()
        if not isinstance(items, list):
            return commits, latest_sha
        for item in items:
            if not isinstance(item, dict):
                continue
            sha = str(item.get("sha") or "")
            if not sha:
                continue
            if latest_sha is None:
                latest_sha = sha
            commit_obj = item.get("commit") or {}
            msg = str(commit_obj.get("message") or "").splitlines()[0][:200]
            author_obj = commit_obj.get("author") or {}
            author = str(author_obj.get("name") or "unknown")[:100]
            date = str(author_obj.get("date") or "")
            commits.append(
                CommitInfo(
                    sha=sha,
                    short_sha=sha[:7],
                    message=msg,
                    author=author,
                    date=date,
                )
            )
    except Exception:
        pass
    return commits, latest_sha
