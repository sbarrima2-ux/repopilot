"""Automated Playwright end-to-end browser tests against a live RepoPilot server.

All tests here run deterministically against local fixtures (zero live internet required).
Optional live GitHub network checks are explicitly excluded from default test runs.
"""

from __future__ import annotations

import io
import socket
import tarfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
import uvicorn

from repopilot.api.app import create_app
from repopilot.config import Settings

REPO_ROOT = Path(__file__).resolve().parents[1]
TASKFLOW_DIR = REPO_ROOT / "examples" / "taskflow-fullstack"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _launch_browser(pw):
    """Launch headless Chromium (falling back to installed system Chrome when Playwright binary is absent)."""
    try:
        return pw.chromium.launch(headless=True)
    except Exception:
        return pw.chromium.launch(headless=True, channel="chrome")


@pytest.fixture(scope="module")
def live_server(tmp_path_factory: pytest.TempPathFactory):
    tmp_dir = tmp_path_factory.mktemp("e2e_server")
    port = _free_port()
    app = create_app(
        Settings(
            db_path=tmp_dir / "e2e.db",
            cache_dir=tmp_dir / "cache",
            allowed_hosts=("127.0.0.1", "localhost"),
        )
    )
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    server.install_signal_handlers = lambda: None  # safe inside pytest worker thread
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 15.0
    while time.time() < deadline:
        try:
            r = httpx.get(f"{base_url}/api/health", timeout=1.0)
            if r.status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        server.should_exit = True
        raise RuntimeError("Live RepoPilot server failed to start for E2E tests.")

    yield base_url

    server.should_exit = True
    thread.join(timeout=5)


def test_full_user_workflow_in_real_browser(live_server: str) -> None:
    playwright = pytest.importorskip("playwright.sync_api")

    console_errors: list[str] = []
    page_errors: list[str] = []

    with playwright.sync_playwright() as pw:
        browser = _launch_browser(pw)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        try:
            # 1. Open app & verify accessible controls + useful error message on invalid path
            page.goto(live_server, wait_until="networkidle")
            assert "RepoPilot" in page.title()

            topbar_form = page.locator("form[aria-label='Analyze repository']")
            topbar_form.get_by_role("button", name="Local").click()
            topbar_form.get_by_label("Repository source").fill("/nonexistent/repopilot/path_404")
            topbar_form.get_by_role("button", name="Analyze").click()

            alert = page.get_by_role("alert")
            alert.wait_for(state="visible", timeout=10000)
            assert "does not exist" in alert.inner_text().lower()
            page.get_by_role("button", name="Dismiss error").click()

            # 2. Analyze local repository & verify Overview
            topbar_form.get_by_label("Repository source").fill(str(TASKFLOW_DIR))
            topbar_form.get_by_role("button", name="Analyze").click()
            page.get_by_role("heading", name="Language Distribution").wait_for(state="visible", timeout=15000)
            body_text = page.locator("main").inner_text()
            assert "taskflow-fullstack" in body_text
            assert "FastAPI" in body_text
            assert "React" in body_text

            # 3. Keyboard navigation: '2' -> Architecture Map (Clusters -> Files), inspect node & Escape closes drawer
            page.keyboard.press("2")
            page.locator(".react-flow__node").first.wait_for(state="visible", timeout=10000)
            assert page.locator(".react-flow__node").count() >= 5  # Clusters mode default (7 clusters)
            page.get_by_role("button", name="Files").click()
            page.locator(".react-flow__node", has_text="task_service.py").first.wait_for(state="visible", timeout=10000)
            assert page.locator(".react-flow__node").count() >= 10
            page.locator(".react-flow__node", has_text="task_service.py").first.click()
            page.locator(".inspector-drawer", has_text="class TaskService").wait_for(
                state="visible", timeout=10000
            )
            assert page.get_by_role("button", name="Copy file path").is_visible()
            page.keyboard.press("Escape")
            page.locator(".inspector-drawer").wait_for(state="hidden", timeout=5000)

            # 4. Keyboard navigation: '/' -> Code Search & open match in Source Inspector
            page.keyboard.press("/")
            search_input = page.locator("input[placeholder*='Search']").first
            search_input.wait_for(state="visible", timeout=5000)
            search_input.fill("calculate_workspace_invoice")
            page.get_by_text("services/billing.py").first.wait_for(state="visible", timeout=10000)
            page.get_by_text("services/billing.py").first.click()
            page.locator(".inspector-drawer").wait_for(state="visible", timeout=5000)
            page.keyboard.press("Escape")
            page.locator(".inspector-drawer").wait_for(state="hidden", timeout=5000)

            # 5. Keyboard navigation: '3' -> Codebase GPS checkpoint persistence across full reload
            page.keyboard.press("3")
            page.get_by_text("Guided Learning Route").wait_for(state="visible", timeout=10000)
            first_toggle = page.locator(".gps-step-card button[aria-pressed]").first
            assert first_toggle.get_attribute("aria-pressed") == "false"
            first_toggle.click()
            page.get_by_text("Completed (1)").wait_for(state="visible", timeout=10000)
            assert first_toggle.get_attribute("aria-pressed") == "true"

            # Reload browser completely, re-open repo from Recent, verify checkpoint stayed checked!
            page.reload(wait_until="networkidle")
            page.get_by_role("button", name="Quick Load").click()
            page.get_by_role("heading", name="Language Distribution").wait_for(state="visible", timeout=10000)
            page.keyboard.press("3")
            page.get_by_text("Completed (1)").wait_for(state="visible", timeout=10000)
            assert page.locator(".gps-step-card button[aria-pressed]").first.get_attribute("aria-pressed") == "true"

            # 6. Keyboard navigation: '4' -> Contribution Radar & filtering
            page.keyboard.press("4")
            page.get_by_text("Contribution Radar").first.wait_for(state="visible", timeout=10000)
            page.get_by_role("button", name="Starter").first.click()
            radar_text = page.locator("main").inner_text()
            assert "billing.py" in radar_text or "TODO" in radar_text

            # 7. Keyboard navigation: '5' -> Change Impact blast radius & heuristic disclosure
            page.keyboard.press("5")
            target_input = page.locator("main input[type='text']").first
            target_input.wait_for(state="visible", timeout=10000)
            target_input.fill("models/task.py")
            page.get_by_role("button", name="Analyze Impact").click()
            page.get_by_text("Blast Radius Subgraph").wait_for(state="visible", timeout=10000)
            impact_text = page.locator("main").inner_text()
            assert "0.82" in impact_text
            assert "heuristic" in impact_text.lower()

            # 8. Export menu links resolve with 200 OK
            page.get_by_role("button", name="Export").click()
            md_href = page.get_by_role("menuitem", name="Markdown Report").get_attribute("href")
            json_href = page.get_by_role("menuitem", name="Full JSON Bundle").get_attribute("href")
            assert md_href and json_href
            md_resp = httpx.get(f"{live_server}{md_href}", timeout=5.0)
            assert md_resp.status_code == 200 and "# RepoPilot Architecture Report" in md_resp.text
            json_resp = httpx.get(f"{live_server}{json_href}", timeout=5.0)
            assert json_resp.status_code == 200 and '"summary"' in json_resp.text
            page.keyboard.press("Escape")

            # 9. Refresh repository analysis button works
            page.get_by_role("button", name="Refresh repository analysis").click()
            page.get_by_role("heading", name="Language Distribution").wait_for(state="visible", timeout=15000)

            # 10. Narrow/responsive layout check (390x844)
            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(250)
            assert page.locator("header.topbar").is_visible()
            page.set_viewport_size({"width": 1440, "height": 900})

            # 11. Delete repository from Recent dropdown returns cleanly to landing
            page.get_by_role("button", name="taskflow-fullstack").click()
            page.get_by_role("button", name="Delete taskflow-fullstack from cache").click()
            page.get_by_text("Understand any codebase").first.wait_for(state="visible", timeout=10000)

            assert not page_errors, f"Uncaught page errors: {page_errors}"
            # Allow 400 console log only from our intentional invalid-path negative test
            unexpected_console = [
                e for e in console_errors if "400" not in e and "status of 400" not in e
            ]
            assert not unexpected_console, f"Unexpected browser console errors: {unexpected_console}"
        finally:
            context.close()
            browser.close()


def test_mocked_github_import_in_browser(live_server: str) -> None:
    """Deterministic browser E2E test for GitHub URL import using mocked GitHub REST responses."""
    playwright = pytest.importorskip("playwright.sync_api")

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        files = {
            "octo-mockapp-main/README.md": b"# MockApp\n",
            "octo-mockapp-main/app.py": b"from core import compute\n\ndef main():\n    return compute(1)\n",
            "octo-mockapp-main/core.py": b"def compute(x):\n    return x + 1\n",
        }
        for name, data in files.items():
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    tar_bytes = buf.getvalue()

    def gh_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/octo/mockapp":
            return httpx.Response(200, json={"default_branch": "main"})
        if request.url.path == "/repos/octo/mockapp/tarball/main":
            return httpx.Response(
                302, headers={"Location": "https://codeload.github.com/octo/mockapp/tar.gz/main"}
            )
        if request.url.host == "codeload.github.com":
            return httpx.Response(200, content=tar_bytes)
        if request.url.path.endswith("/issues"):
            return httpx.Response(
                200,
                json=[
                    {
                        "number": 7,
                        "title": "Add CLI help examples",
                        "html_url": "https://github.com/octo/mockapp/issues/7",
                        "labels": [{"name": "good first issue"}],
                    }
                ],
            )
        return httpx.Response(200, json=[])

    orig_client = httpx.Client

    def mock_gh_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(gh_handler)
        return orig_client(*args, **kwargs)

    with patch("repopilot.analyzer.ingestion.httpx.Client", side_effect=mock_gh_client):
        with playwright.sync_playwright() as pw:
            browser = _launch_browser(pw)
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()
            try:
                page.goto(live_server, wait_until="networkidle")
                topbar_form = page.locator("form[aria-label='Analyze repository']")
                topbar_form.get_by_role("button", name="GitHub").click()
                topbar_form.get_by_label("Repository source").fill("https://github.com/octo/mockapp")
                topbar_form.get_by_role("button", name="Analyze").click()

                page.get_by_role("heading", name="Language Distribution").wait_for(
                    state="visible", timeout=15000
                )
                assert "octo/mockapp" in page.locator("main").inner_text()

                # Switch to Contribution Radar and verify mocked good first issue appears
                page.keyboard.press("4")
                page.get_by_text("Add CLI help examples").wait_for(state="visible", timeout=10000)

                # Clean up mocked repo
                page.get_by_role("button", name="octo/mockapp").click()
                page.get_by_role("button", name="Delete octo/mockapp from cache").click()
                page.get_by_text("Understand any codebase").first.wait_for(state="visible", timeout=10000)
            finally:
                context.close()
                browser.close()
