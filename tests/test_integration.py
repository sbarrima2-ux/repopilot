"""End-to-end FastAPI integration, Git commit comparison, export, and CLI tests."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from fastapi.testclient import TestClient

from repopilot.api.app import create_app
from repopilot.cli import main as cli_main
from repopilot.config import Settings

REPO_ROOT = Path(__file__).resolve().parents[1]
TASKFLOW_DIR = REPO_ROOT / "examples" / "taskflow-fullstack"


def _client(tmp_path: Path) -> TestClient:
    app = create_app(Settings(db_path=tmp_path / "integration.db", cache_dir=tmp_path / "cache"))
    return TestClient(app)


def test_full_api_workflow_on_taskflow(tmp_path: Path) -> None:
    client = _client(tmp_path)

    # Health
    health = client.get("/api/health")
    assert health.status_code == 200
    assert "python" in health.json()["tree_sitter_languages"]
    assert health.json()["ai_enabled"] is False

    # Analyze local repo
    resp = client.post("/api/repos/analyze", json={"source_type": "local", "source": str(TASKFLOW_DIR)})
    assert resp.status_code == 200
    summary = resp.json()
    repo_id = summary["repo_id"]
    assert summary["total_files"] >= 10
    assert summary["total_internal_edges"] >= 15

    # Recent repos list
    listed = client.get("/api/repos")
    assert listed.status_code == 200
    assert any(r["repo_id"] == repo_id for r in listed.json())

    # Tree
    tree = client.get(f"/api/repos/{repo_id}/tree")
    assert tree.status_code == 200
    assert tree.json()["type"] == "dir"

    # Graph: files, clusters, and filters (hide_tests, layer, language, search)
    g_files = client.get(f"/api/repos/{repo_id}/graph", params={"mode": "files"})
    assert g_files.status_code == 200
    assert len(g_files.json()["nodes"]) >= 10

    g_no_tests = client.get(f"/api/repos/{repo_id}/graph", params={"mode": "files", "hide_tests": True})
    assert g_no_tests.status_code == 200
    assert all(not n["is_test"] for n in g_no_tests.json()["nodes"])

    g_clusters = client.get(f"/api/repos/{repo_id}/graph", params={"mode": "clusters"})
    assert g_clusters.status_code == 200
    assert len(g_clusters.json()["nodes"]) >= 2

    # File detail
    fdet = client.get(f"/api/repos/{repo_id}/file", params={"path": "services/task_service.py"})
    assert fdet.status_code == 200
    assert "class TaskService" in fdet.json()["content"]
    assert "api/main.py" in fdet.json()["dependents"]

    # Search
    srch = client.get(f"/api/repos/{repo_id}/search", params={"q": "calculate_workspace_invoice", "kind": "all"})
    assert srch.status_code == 200
    assert srch.json()["total"] >= 1

    # Codebase GPS + checkpoint persistence
    gps = client.get(f"/api/repos/{repo_id}/gps").json()
    assert gps["total_checkpoints"] >= 4
    first_cp = gps["route"][0]["id"]
    upd = client.put(f"/api/repos/{repo_id}/gps/checkpoints/{first_cp}", json={"completed": True})
    assert upd.status_code == 200
    assert upd.json()["completed_count"] == 1
    assert client.get(f"/api/repos/{repo_id}/gps").json()["completed_count"] == 1

    # Contribution Radar & Heatmap
    radar = client.get(f"/api/repos/{repo_id}/radar")
    assert radar.status_code == 200
    assert radar.json()["total_opportunities"] >= 3

    heatmap = client.get(f"/api/repos/{repo_id}/heatmap")
    assert heatmap.status_code == 200
    assert heatmap.json()["max_complexity"] >= 5

    # Change Impact: file-level multi-hop + symbol-level
    impact = client.get(
        f"/api/repos/{repo_id}/impact",
        params={"target_type": "file", "target_id": "models/task.py", "max_depth": 4},
    )
    assert impact.status_code == 200
    imp_data = impact.json()
    assert imp_data["direct_count"] >= 2
    assert imp_data["indirect_count"] >= 1
    assert imp_data["touches_entry_point"] is True
    assert "tests/test_task_service.py" in imp_data["affected_tests"]
    # Verify linear per-hop attenuation (~0.82 at depth 2 for verified static chain)
    depth2 = [i for i in imp_data["impacted"] if i["depth"] == 2]
    assert depth2 and depth2[0]["confidence"] >= 0.75

    # Exports
    for fmt, expected_token in (("markdown", "# RepoPilot Architecture Report"), ("mermaid", "flowchart LR"), ("json", '"summary"')):
        exp = client.get(f"/api/repos/{repo_id}/export", params={"format": fmt})
        assert exp.status_code == 200
        assert expected_token in exp.text

    # Delete repo
    assert client.delete(f"/api/repos/{repo_id}").status_code == 200
    assert client.get(f"/api/repos/{repo_id}").status_code == 404


def test_async_job_and_git_commit_comparison(tmp_path: Path) -> None:
    repo = tmp_path / "git_demo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Dev"], cwd=repo, check=True)

    (repo / "core.py").write_text("def base(x):\n    return x + 1\n", encoding="utf-8")
    (repo / "app.py").write_text("from core import base\n\ndef main():\n    return base(1)\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "v1 initial"], cwd=repo, check=True)
    sha1 = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()

    # Commit 2: add new module + dependency + branch complexity
    (repo / "rules.py").write_text(
        "def score(a, b):\n    if a > 0:\n        if b > 0:\n            return a + b\n    return 0\n",
        encoding="utf-8",
    )
    (repo / "app.py").write_text(
        "from core import base\nfrom rules import score\n\ndef main():\n    return score(base(1), 2)\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "v2 add rules"], cwd=repo, check=True)
    sha2 = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()

    client = _client(tmp_path)
    job = client.post("/api/repos/analyze/async", json={"source_type": "local", "source": str(repo)}).json()
    repo_id = None
    for _ in range(40):
        st = client.get(f"/api/jobs/{job['job_id']}").json()
        if st["status"] == "completed":
            repo_id = st["repo_id"]
            break
        assert st["status"] != "failed", st.get("error")
        time.sleep(0.05)
    assert repo_id is not None

    commits = client.get(f"/api/repos/{repo_id}/commits").json()
    assert len(commits) >= 2

    cmp = client.post(f"/api/repos/{repo_id}/compare", json={"base_ref": sha1, "head_ref": sha2})
    assert cmp.status_code == 200
    data = cmp.json()
    assert "rules.py" in data["files_added"]
    assert {"source": "app.py", "target": "rules.py"} in data["edges_added"]
    assert data["complexity_delta"] > 0


def test_empty_repo_unsupported_files_and_cli(tmp_path: Path) -> None:
    empty_dir = tmp_path / "empty_repo"
    empty_dir.mkdir()
    (empty_dir / "notes.xyz").write_text("unsupported custom text", encoding="utf-8")

    client = _client(tmp_path)
    res = client.post("/api/repos/analyze", json={"source_type": "local", "source": str(empty_dir)})
    assert res.status_code == 200
    assert res.json()["analyzed_code_files"] == 0

    # Invalid local path -> 400
    bad = client.post("/api/repos/analyze", json={"source_type": "local", "source": str(tmp_path / "nope")})
    assert bad.status_code == 400

    # CLI smoke test
    out_md = tmp_path / "report.md"
    exit_code = cli_main(["analyze", str(TASKFLOW_DIR), "--format", "markdown", "--output", str(out_md)])
    assert exit_code == 0
    assert "# RepoPilot Architecture Report" in out_md.read_text(encoding="utf-8")
