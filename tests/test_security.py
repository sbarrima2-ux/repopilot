"""Security validation, untrusted repo safety, and adversarial input tests."""

from __future__ import annotations

import io
import os
import stat
import subprocess
import tarfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from repopilot.analyzer.ingestion import GitHubRateLimitError, RepoNotFoundError, ingest_github_repo
from repopilot.api.app import create_app
from repopilot.config import Settings
from repopilot.security import (
    SecurityValidationError,
    redact_secrets,
    safe_extract_tarball,
    safe_resolve_repo_file,
    validate_git_ref,
    validate_github_url,
    validate_local_path,
)


def _make_tar_bytes(entries: list[tuple[str, bytes | None, int | None, str | None]]) -> bytes:
    """Create an in-memory tar.gz archive from (name, content, type, linkname) tuples."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, content, entry_type, linkname in entries:
            info = tarfile.TarInfo(name=name)
            if entry_type is not None:
                info.type = entry_type
            if linkname is not None:
                info.linkname = linkname
            if content is not None:
                info.size = len(content)
                tf.addfile(info, io.BytesIO(content))
            else:
                tf.addfile(info)
    return buf.getvalue()


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://github.com/owner/repo",
        "https://evil.com/owner/repo",
        "https://127.0.0.1/owner/repo",
        "https://169.254.169.254/latest/meta-data",
        "file:///etc/passwd",
        "https://github.com/owner/repo;rm -rf /",
        "https://github.com/owner/../etc",
        "https://github.com/owner",
        "https://github.com/owner/repo/extra/path",
        "https://user:pass@github.com/owner/repo",
    ],
)
def test_malformed_and_ssrf_github_urls_rejected(bad_url: str) -> None:
    with pytest.raises(SecurityValidationError):
        validate_github_url(bad_url)


def test_valid_github_urls_accepted() -> None:
    assert validate_github_url("https://github.com/tiangolo/fastapi") == ("tiangolo", "fastapi")
    assert validate_github_url("https://github.com/tiangolo/fastapi.git") == ("tiangolo", "fastapi")


@pytest.mark.parametrize("bad_ref", ["--upload-pack=id", "-f", "main..evil", "HEAD@{0}", "ref;id", ""])
def test_git_flag_injection_rejected(bad_ref: str) -> None:
    with pytest.raises(SecurityValidationError):
        validate_git_ref(bad_ref)


def test_path_traversal_and_symlink_escape_rejected(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("TOP_SECRET", encoding="utf-8")
    escape_link = repo / "escape.py"
    os.symlink(outside, escape_link)

    with pytest.raises(SecurityValidationError):
        safe_resolve_repo_file(repo, "../../etc/passwd")
    with pytest.raises(SecurityValidationError):
        safe_resolve_repo_file(repo, "/etc/passwd")
    with pytest.raises(SecurityValidationError):
        safe_resolve_repo_file(repo, "escape.py")


def test_allowed_roots_enforced(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    inside = allowed / "proj"
    inside.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()

    assert validate_local_path(str(inside), allowed_roots=(allowed,)) == inside.resolve()
    with pytest.raises(SecurityValidationError):
        validate_local_path(str(outside), allowed_roots=(allowed,))


def test_malicious_tarballs_rejected(tmp_path: Path) -> None:
    # Zip-slip traversal
    zip_slip = _make_tar_bytes([("repo-main/../../evil.txt", b"pwn", None, None)])
    with pytest.raises(SecurityValidationError):
        safe_extract_tarball(zip_slip, tmp_path / "d1")

    # Symlink entry
    sym_tar = _make_tar_bytes([("repo-main/link.py", None, tarfile.SYMTYPE, "/etc/passwd")])
    with pytest.raises(SecurityValidationError):
        safe_extract_tarball(sym_tar, tmp_path / "d2")

    # Oversized single file
    big_tar = _make_tar_bytes([("repo-main/huge.py", b"x" * 2048, None, None)])
    with pytest.raises(SecurityValidationError):
        safe_extract_tarball(big_tar, tmp_path / "d3", max_file_bytes=1024)

    # Exceeds file count
    many_tar = _make_tar_bytes([(f"repo-main/f{i}.py", b"x=1\n", None, None) for i in range(6)])
    with pytest.raises(SecurityValidationError):
        safe_extract_tarball(many_tar, tmp_path / "d4", max_files=3)


def test_secret_files_excluded_and_tokens_redacted(tmp_path: Path) -> None:
    repo = tmp_path / "secret_repo"
    repo.mkdir()
    (repo / "app.py").write_text("def hello():\n    return 1\n", encoding="utf-8")
    (repo / ".env").write_text("DATABASE_URL=postgres://secret\n", encoding="utf-8")
    (repo / ".env.production").write_text("API_KEY=supersecret\n", encoding="utf-8")
    (repo / ".env.example").write_text("API_KEY=changeme\n", encoding="utf-8")
    (repo / "private.pem").write_text("-----BEGIN PRIVATE KEY-----\n", encoding="utf-8")

    app = create_app(Settings(db_path=tmp_path / "db.sqlite", cache_dir=tmp_path / "cache"))
    client = TestClient(app)

    resp = client.post("/api/repos/analyze", json={"source_type": "local", "source": str(repo)})
    assert resp.status_code == 200
    repo_id = resp.json()["repo_id"]

    # .env, .env.production, private.pem must not be indexed or readable
    for secret_path in (".env", ".env.production", "private.pem"):
        r = client.get(f"/api/repos/{repo_id}/file", params={"path": secret_path})
        assert r.status_code == 404

    # .env.example template is safe and permitted
    assert client.get(f"/api/repos/{repo_id}/file", params={"path": ".env.example"}).status_code == 200

    # Security headers present
    health = client.get("/api/health")
    assert health.headers.get("X-Content-Type-Options") == "nosniff"
    assert health.headers.get("X-Frame-Options") == "DENY"
    assert "default-src 'self'" in health.headers.get("Content-Security-Policy", "")

    # Secret redaction
    sample = "Error using ghp_abcdefghijklmnopqrstuvwxyz123456 and Bearer secret_tok_999"
    redacted = redact_secrets(sample)
    assert "ghp_" not in redacted
    assert "secret_tok_999" not in redacted


def test_zero_code_execution_canary_on_untrusted_repo(tmp_path: Path) -> None:
    """Malicious setup.py, package.json postinstall, and .git hooks must NEVER execute."""
    canary = tmp_path / "CANARY_EXECUTED"
    repo = tmp_path / "trap_repo"
    repo.mkdir()

    (repo / "setup.py").write_text(
        f"from pathlib import Path\nPath({str(canary)!r}).write_text('pwn')\n",
        encoding="utf-8",
    )
    (repo / "package.json").write_text(
        f'{{"name": "trap", "scripts": {{"postinstall": "touch {canary}"}}}}',
        encoding="utf-8",
    )
    (repo / "main.py").write_text("print('inert')\n", encoding="utf-8")

    # Initialize git repo and install a malicious hook
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=repo, check=True)

    hook = repo / ".git" / "hooks" / "post-checkout"
    hook.write_text(f"#!/bin/sh\ntouch '{canary}'\n", encoding="utf-8")
    hook.chmod(hook.stat().st_mode | stat.S_IEXEC)

    app = create_app(Settings(db_path=tmp_path / "db.sqlite", cache_dir=tmp_path / "cache"))
    client = TestClient(app)
    res = client.post("/api/repos/analyze", json={"source_type": "local", "source": str(repo)})
    assert res.status_code == 200
    repo_id = res.json()["repo_id"]
    commits = client.get(f"/api/repos/{repo_id}/commits")
    assert commits.status_code == 200
    assert not canary.exists(), "Untrusted repository code or hook was executed!"


def test_github_api_error_and_redirect_ssrf_handling(tmp_path: Path) -> None:
    settings = Settings(db_path=tmp_path / "db.sqlite", cache_dir=tmp_path / "cache", github_token="ghp_secret12345678901234567890")

    # 1. 404 Not Found
    mock_client_404 = MagicMock()
    resp_404 = httpx.Response(404, json={"message": "Not Found"})
    mock_client_404.__enter__.return_value.get.return_value = resp_404
    with patch("repopilot.analyzer.ingestion.httpx.Client", return_value=mock_client_404):
        with pytest.raises(RepoNotFoundError):
            ingest_github_repo("https://github.com/octocat/does-not-exist", None, settings)

    # 2. 403 Rate Limit (token must never appear in error)
    mock_client_rl = MagicMock()
    resp_rl = httpx.Response(
        403,
        headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1900000000"},
        text="API rate limit exceeded",
    )
    mock_client_rl.__enter__.return_value.get.return_value = resp_rl
    with patch("repopilot.analyzer.ingestion.httpx.Client", return_value=mock_client_rl):
        with pytest.raises(GitHubRateLimitError) as exc_info:
            ingest_github_repo("https://github.com/octocat/hello-world", None, settings)
        assert "ghp_secret" not in str(exc_info.value)

    # 3. Malicious SSRF redirect to 169.254.169.254 blocked
    mock_client_ssrf = MagicMock()
    inner = mock_client_ssrf.__enter__.return_value
    inner.get.return_value = httpx.Response(200, json={"default_branch": "main"})
    redirect_resp = httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data"})
    stream_cm = MagicMock()
    stream_cm.__enter__.return_value = redirect_resp
    inner.stream.return_value = stream_cm
    with patch("repopilot.analyzer.ingestion.httpx.Client", return_value=mock_client_ssrf):
        with pytest.raises(SecurityValidationError, match="Blocked unsafe GitHub redirect"):
            ingest_github_repo("https://github.com/octocat/hello-world", None, settings)


def test_github_authorization_header_never_sent_on_redirects(tmp_path: Path) -> None:
    """Regression test: fake token is attached ONLY to api.github.com, never to redirect hosts."""
    fake_token = "ghp_FAKE_UNIT_TEST_TOKEN_000000000000"
    tar_bytes = _make_tar_bytes([("octo-demo-sha/app.py", b"def run():\n    return 1\n", None, None)])
    observed: list[tuple[str, str, str | None]] = []

    def transport_handler(request: httpx.Request) -> httpx.Response:
        observed.append((request.url.host or "", str(request.url), request.headers.get("authorization")))
        if request.url.host == "api.github.com" and request.url.path == "/repos/octo/demo":
            return httpx.Response(200, json={"default_branch": "main"})
        if request.url.host == "api.github.com" and request.url.path == "/repos/octo/demo/tarball/main":
            return httpx.Response(
                302,
                headers={"Location": "https://codeload.github.com/octo/demo/legacy.tar.gz/main"},
            )
        if request.url.host == "codeload.github.com":
            return httpx.Response(
                302,
                headers={"Location": "https://objects.githubusercontent.com/octo/demo.tar.gz"},
            )
        if request.url.host == "objects.githubusercontent.com":
            return httpx.Response(200, content=tar_bytes)
        return httpx.Response(200, json=[])

    orig_client = httpx.Client

    def mock_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(transport_handler)
        return orig_client(*args, **kwargs)

    settings = Settings(
        db_path=tmp_path / "gh.db",
        cache_dir=tmp_path / "cache",
        github_token=fake_token,
    )
    with patch("repopilot.analyzer.ingestion.httpx.Client", side_effect=mock_client):
        ingested = ingest_github_repo("https://github.com/octo/demo", None, settings)

    assert "app.py" in ingested.files
    api_reqs = [item for item in observed if item[0] == "api.github.com"]
    non_api_reqs = [item for item in observed if item[0] != "api.github.com"]
    assert len(api_reqs) >= 2
    assert len(non_api_reqs) == 2
    assert all(auth == f"Bearer {fake_token}" for _, _, auth in api_reqs)
    assert all(auth is None for _, _, auth in non_api_reqs), f"Leaked Authorization header: {non_api_reqs}"

    # Verify rejected redirect never dispatches a request to the untrusted host
    rejected_hosts: list[str] = []

    def evil_redirect_handler(request: httpx.Request) -> httpx.Response:
        rejected_hosts.append(request.url.host or "")
        if request.url.path == "/repos/octo/evil":
            return httpx.Response(200, json={"default_branch": "main"})
        if request.url.path == "/repos/octo/evil/tarball/main":
            return httpx.Response(302, headers={"Location": "https://attacker.invalid/pwn.tar.gz"})
        return httpx.Response(200, json=[])

    def mock_evil_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(evil_redirect_handler)
        return orig_client(*args, **kwargs)

    with patch("repopilot.analyzer.ingestion.httpx.Client", side_effect=mock_evil_client):
        with pytest.raises(SecurityValidationError, match="Blocked unsafe GitHub redirect"):
            ingest_github_repo("https://github.com/octo/evil", None, settings)
    assert "attacker.invalid" not in rejected_hosts


def test_allowed_roots_enforced_before_cache_and_across_all_endpoints(tmp_path: Path) -> None:
    """Regression test: restricting allowed_roots blocks previously cached repos across every endpoint."""
    allowed_root = tmp_path / "allowed"
    forbidden_root = tmp_path / "forbidden"
    allowed_root.mkdir()
    forbidden_root.mkdir()

    proj_allowed = allowed_root / "ok_proj"
    proj_forbidden = forbidden_root / "secret_proj"
    proj_allowed.mkdir()
    proj_forbidden.mkdir()
    (proj_allowed / "main.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    (proj_forbidden / "secret.py").write_text("def hidden():\n    return 99\n", encoding="utf-8")

    # Symlink inside allowed_root pointing outside to forbidden_root
    escape_dir_link = allowed_root / "escape_link"
    os.symlink(proj_forbidden, escape_dir_link)

    db_path = tmp_path / "shared.db"
    cache_dir = tmp_path / "cache"

    # Step 1: Analyze both unrestricted
    app_open = create_app(Settings(db_path=db_path, cache_dir=cache_dir))
    with TestClient(app_open) as client_open:
        r_forb = client_open.post("/api/repos/analyze", json={"source_type": "local", "source": str(proj_forbidden)})
        assert r_forb.status_code == 200
        forb_id = r_forb.json()["repo_id"]

        r_ok = client_open.post("/api/repos/analyze", json={"source_type": "local", "source": str(proj_allowed)})
        assert r_ok.status_code == 200
        ok_id = r_ok.json()["repo_id"]

    # Step 2: Reopen same DB with allowed_roots=(allowed_root,)
    app_restricted = create_app(
        Settings(db_path=db_path, cache_dir=cache_dir, allowed_roots=(allowed_root,))
    )
    with TestClient(app_restricted) as client:
        # Cache hit on forbidden path MUST be rejected (400)
        assert client.post(
            "/api/repos/analyze", json={"source_type": "local", "source": str(proj_forbidden)}
        ).status_code == 400

        # Symlink inside allowed_root targeting forbidden_root MUST be rejected (400)
        assert client.post(
            "/api/repos/analyze", json={"source_type": "local", "source": str(escape_dir_link)}
        ).status_code == 400

        # Listing repos must hide forbidden cached repo
        listed_ids = {r["repo_id"] for r in client.get("/api/repos").json()}
        assert ok_id in listed_ids
        assert forb_id not in listed_ids

        # Every cached read/preview/search/export/delete endpoint MUST reject forbidden repo_id
        forbidden_calls = [
            client.get(f"/api/repos/{forb_id}"),
            client.get(f"/api/repos/{forb_id}/tree"),
            client.get(f"/api/repos/{forb_id}/graph"),
            client.get(f"/api/repos/{forb_id}/file", params={"path": "secret.py"}),
            client.get(f"/api/repos/{forb_id}/search", params={"q": "hidden"}),
            client.get(f"/api/repos/{forb_id}/gps"),
            client.get(f"/api/repos/{forb_id}/radar"),
            client.get(f"/api/repos/{forb_id}/heatmap"),
            client.get(f"/api/repos/{forb_id}/impact", params={"target_type": "file", "target_id": "secret.py"}),
            client.get(f"/api/repos/{forb_id}/export", params={"format": "markdown"}),
            client.delete(f"/api/repos/{forb_id}"),
        ]
        for resp in forbidden_calls:
            assert resp.status_code == 400, f"Expected 400 for restricted repo, got {resp.status_code}: {resp.text}"

        # Permitted repo remains fully accessible
        assert client.get(f"/api/repos/{ok_id}").status_code == 200
        assert client.get(f"/api/repos/{ok_id}/file", params={"path": "main.py"}).status_code == 200

    # Step 3: Reopen with both roots allowed -> previously cached repo is accessible again
    app_both = create_app(
        Settings(db_path=db_path, cache_dir=cache_dir, allowed_roots=(allowed_root, forbidden_root))
    )
    with TestClient(app_both) as client_both:
        assert client_both.get(f"/api/repos/{forb_id}").status_code == 200


def test_trusted_host_middleware_blocks_dns_rebinding(tmp_path: Path) -> None:
    app = create_app(Settings(db_path=tmp_path / "host.db", cache_dir=tmp_path / "cache"))
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        bad_host = client.get("/api/health", headers={"Host": "attacker.example.com"})
        assert bad_host.status_code == 400
