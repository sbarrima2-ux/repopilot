"""Reliability tests for bounded job queues, concurrency, cache freshness, shutdown, and resource cleanup."""

from __future__ import annotations

import io
import subprocess
import tarfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from repopilot.analyzer.pipeline import JobQueueFullError, RepoPilotService, ServiceShutdownError
from repopilot.api.app import create_app
from repopilot.config import Settings
from repopilot.models import AnalyzeRequest
from repopilot.security import SecurityValidationError, safe_git_archive_bytes


def test_cache_freshness_invalidation_and_stale_source_detection(tmp_path: Path) -> None:
    repo = tmp_path / "live_proj"
    repo.mkdir()
    src_file = repo / "calc.py"
    src_file.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")

    svc = RepoPilotService(Settings(db_path=tmp_path / "db.sqlite", cache_dir=tmp_path / "cache"))
    try:
        # First analysis
        s1 = svc.analyze_repo(AnalyzeRequest(source_type="local", source=str(repo)))
        stages: list[str] = []
        s2 = svc.analyze_repo(
            AnalyzeRequest(source_type="local", source=str(repo)),
            progress_cb=lambda _p, st: stages.append(st),
        )
        assert "loaded_from_cache" in stages
        assert s2.analyzed_at == s1.analyzed_at
        assert svc.get_file_detail(s1.repo_id, "calc.py").stale is False

        # Modify file on disk -> preview detects drift immediately
        time.sleep(0.02)
        src_file.write_text(
            "def add(a, b):\n    return a + b\n\ndef mul(a, b):\n    return a * b\n",
            encoding="utf-8",
        )
        stale_detail = svc.get_file_detail(s1.repo_id, "calc.py")
        assert stale_detail.stale is True
        assert stale_detail.stale_reason is not None

        # Next analyze_repo(force_refresh=False) auto-invalidates stale cache
        stages_after: list[str] = []
        s3 = svc.analyze_repo(
            AnalyzeRequest(source_type="local", source=str(repo), force_refresh=False),
            progress_cb=lambda _p, st: stages_after.append(st),
        )
        assert "loaded_from_cache" not in stages_after
        assert s3.total_symbols == 2
        assert svc.get_file_detail(s3.repo_id, "calc.py").stale is False
    finally:
        svc.close()


def test_concurrent_same_repo_analysis_serializes_cleanly(tmp_path: Path) -> None:
    repo = tmp_path / "concurrent_proj"
    repo.mkdir()
    (repo / "a.py").write_text("def a():\n    return 1\n", encoding="utf-8")
    (repo / "b.py").write_text("from a import a\n\ndef b():\n    return a() + 1\n", encoding="utf-8")

    svc = RepoPilotService(Settings(db_path=tmp_path / "conc.db", cache_dir=tmp_path / "cache"))
    try:
        def _worker(_i: int):
            return svc.analyze_repo(
                AnalyzeRequest(source_type="local", source=str(repo), force_refresh=True)
            )

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(_worker, range(6)))

        assert len(results) == 6
        assert len({r.repo_id for r in results}) == 1
        assert all(r.total_internal_edges == 1 for r in results)
    finally:
        svc.close()


def test_bounded_job_queue_retention_and_graceful_shutdown(tmp_path: Path) -> None:
    repo = tmp_path / "job_proj"
    repo.mkdir()
    (repo / "main.py").write_text("x = 1\n", encoding="utf-8")

    settings = Settings(
        db_path=tmp_path / "jobs.db",
        cache_dir=tmp_path / "cache",
        max_concurrent_jobs=1,
        max_queued_jobs=2,
        max_retained_jobs=3,
    )
    svc = RepoPilotService(settings)
    gate = threading.Event()
    started = threading.Event()
    orig_analyze = svc.analyze_repo

    def slow_analyze(req, progress_cb=None):
        started.set()
        gate.wait(timeout=5)
        return orig_analyze(req, progress_cb=progress_cb)

    try:
        with patch.object(svc, "analyze_repo", side_effect=slow_analyze):
            j1 = svc.start_async_analysis(AnalyzeRequest(source_type="local", source=str(repo)))
            assert started.wait(timeout=3)
            j2 = svc.start_async_analysis(AnalyzeRequest(source_type="local", source=str(repo)))
            # Queue is now at max_queued_jobs=2 (1 running + 1 queued)
            with pytest.raises(JobQueueFullError):
                svc.start_async_analysis(AnalyzeRequest(source_type="local", source=str(repo)))
            gate.set()

        # Wait for j1 and j2 to finish
        for jid in (j1.job_id, j2.job_id):
            for _ in range(50):
                st = svc.get_job(jid)
                if st and st.status in ("completed", "failed"):
                    break
                time.sleep(0.02)

        # Submit 4 more fast jobs -> retained terminal jobs must be capped at max_retained_jobs=3
        for _ in range(4):
            j = svc.start_async_analysis(AnalyzeRequest(source_type="local", source=str(repo)))
            for _ in range(50):
                st = svc.get_job(j.job_id)
                if st and st.status == "completed":
                    break
                time.sleep(0.02)

        with svc._jobs_lock:
            assert len(svc._jobs) <= 3

        # After shutdown, new async submissions are rejected with ServiceShutdownError
        svc.close()
        with pytest.raises(ServiceShutdownError):
            svc.start_async_analysis(AnalyzeRequest(source_type="local", source=str(repo)))
    finally:
        gate.set()
        svc.close()


def test_github_delete_cleans_cached_directory_and_atomic_swap(tmp_path: Path) -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        data = b"def hi():\n    return 'hi'\n"
        ti = tarfile.TarInfo("octo-demo-1/hi.py")
        ti.size = len(data)
        tf.addfile(ti, io.BytesIO(data))
    tar_bytes = buf.getvalue()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/octo/demo":
            return httpx.Response(200, json={"default_branch": "main"})
        if request.url.path == "/repos/octo/demo/tarball/main":
            return httpx.Response(302, headers={"Location": "https://codeload.github.com/octo/demo/tar.gz/main"})
        if request.url.host == "codeload.github.com":
            return httpx.Response(200, content=tar_bytes)
        return httpx.Response(200, json=[])

    orig_client = httpx.Client

    def mock_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return orig_client(*args, **kwargs)

    cache_dir = tmp_path / "cache"
    app = create_app(Settings(db_path=tmp_path / "gh_cleanup.db", cache_dir=cache_dir))
    with TestClient(app) as client:
        with patch("repopilot.analyzer.ingestion.httpx.Client", side_effect=mock_client):
            res1 = client.post(
                "/api/repos/analyze",
                json={"source_type": "github", "source": "https://github.com/octo/demo"},
            )
            assert res1.status_code == 200
            repo_id = res1.json()["repo_id"]
            # Force refresh triggers atomic swap over existing cache dir
            res2 = client.post(
                "/api/repos/analyze",
                json={"source_type": "github", "source": "https://github.com/octo/demo", "force_refresh": True},
            )
            assert res2.status_code == 200

        extracted_dir = cache_dir / "github" / "octo__demo__main"
        assert extracted_dir.is_dir()

        # Deleting repo must remove cached GitHub directory cleanly
        assert client.delete(f"/api/repos/{repo_id}").status_code == 200
        assert not extracted_dir.exists()


def test_git_archive_byte_limit_enforced(tmp_path: Path) -> None:
    repo = tmp_path / "big_git"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=repo, check=True)
    (repo / "blob.txt").write_text("A" * 20000, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

    with pytest.raises(SecurityValidationError, match="exceeds maximum size limit"):
        safe_git_archive_bytes(repo, "HEAD", max_bytes=4096)
