"""FastAPI application exposing RepoPilot's REST API and optional compiled SPA frontend."""

from __future__ import annotations

from contextlib import asynccontextmanager
import os
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from repopilot import __version__
from repopilot.analyzer.ingestion import (
    GitHubRateLimitError,
    RepoNotFoundError,
    UpstreamNetworkError,
)
from repopilot.analyzer.parsers import available_tree_sitter_languages
from repopilot.analyzer.pipeline import (
    AnalysisNotFoundError,
    JobQueueFullError,
    RepoPilotService,
    ServiceShutdownError,
)
from repopilot.config import Settings
from repopilot.models import (
    AnalyzeRequest,
    CheckpointUpdate,
    CommitInfo,
    CompareRequest,
    CompareResponse,
    FileDetailResponse,
    GPSResponse,
    GraphResponse,
    HealthResponse,
    HeatmapResponse,
    ImpactResponse,
    JobStatus,
    RadarResponse,
    RepoListItem,
    RepoSummary,
    SearchResponse,
    TreeNode,
)
from repopilot.security import SecurityValidationError, redact_secrets


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach baseline hardening headers to every HTTP response."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"
        )
        return response


def _find_frontend_dist() -> Path | None:
    env_dist = os.environ.get("REPOPILOT_FRONTEND_DIST")
    candidates: list[Path] = []
    if env_dist:
        candidates.append(Path(env_dist).expanduser())
    # 1. Packaged static assets bundled inside wheel/sdist (repopilot/_static)
    pkg_static = Path(__file__).resolve().parents[1] / "_static"
    candidates.append(pkg_static)
    # 2. Checkout dev fallback (backend/repopilot/api/app.py -> parents[3] is repo root)
    if len(Path(__file__).resolve().parents) > 3:
        repo_root = Path(__file__).resolve().parents[3]
        candidates.append(repo_root / "frontend" / "dist")
    for cand in candidates:
        if (cand / "index.html").is_file():
            return cand.resolve()
    return None


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create a configured RepoPilot FastAPI application instance."""
    cfg = settings or Settings.from_env()
    service = RepoPilotService(cfg)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            service.close()

    application = FastAPI(
        title="RepoPilot API",
        version=__version__,
        description="Understand any codebase — deterministic architecture maps, Codebase GPS, Contribution Radar, and Change Impact.",
        lifespan=lifespan,
    )
    application.state.service = service
    application.state.settings = cfg

    if cfg.allowed_hosts:
        application.add_middleware(TrustedHostMiddleware, allowed_hosts=list(cfg.allowed_hosts))
    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "http://127.0.0.1:8420",
            "http://localhost:8420",
        ],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    @application.exception_handler(SecurityValidationError)
    async def _handle_security_error(_: Request, exc: SecurityValidationError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": redact_secrets(str(exc))})

    @application.exception_handler(AnalysisNotFoundError)
    async def _handle_not_found(_: Request, exc: AnalysisNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": redact_secrets(str(exc))})

    @application.exception_handler(RepoNotFoundError)
    async def _handle_repo_not_found(_: Request, exc: RepoNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": redact_secrets(str(exc))})

    @application.exception_handler(GitHubRateLimitError)
    async def _handle_rate_limit(_: Request, exc: GitHubRateLimitError) -> JSONResponse:
        return JSONResponse(status_code=429, content={"detail": redact_secrets(str(exc))})

    @application.exception_handler(JobQueueFullError)
    async def _handle_job_queue_full(_: Request, exc: JobQueueFullError) -> JSONResponse:
        return JSONResponse(status_code=429, content={"detail": redact_secrets(str(exc))})

    @application.exception_handler(ServiceShutdownError)
    async def _handle_service_shutdown(_: Request, exc: ServiceShutdownError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": redact_secrets(str(exc))})

    @application.exception_handler(UpstreamNetworkError)
    async def _handle_upstream(_: Request, exc: UpstreamNetworkError) -> JSONResponse:
        return JSONResponse(status_code=502, content={"detail": redact_secrets(str(exc))})

    @application.exception_handler(Exception)
    async def _handle_unexpected(_: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error while processing request."},
        )

    @application.get("/api/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            version=__version__,
            tree_sitter_languages=available_tree_sitter_languages(),
            ai_enabled=cfg.optional_ai_enabled,
        )

    @application.get("/api/repos", response_model=list[RepoListItem])
    def list_repos() -> list[RepoListItem]:
        return service.list_repos()

    @application.post("/api/repos/analyze", response_model=RepoSummary)
    def analyze_repo(req: AnalyzeRequest) -> RepoSummary:
        return service.analyze_repo(req)

    @application.post("/api/repos/analyze/async", response_model=JobStatus)
    def analyze_repo_async(req: AnalyzeRequest) -> JobStatus:
        return service.start_async_analysis(req)

    @application.get("/api/jobs/{job_id}", response_model=JobStatus)
    def get_job(job_id: str) -> JobStatus:
        job = service.get_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
        return job

    @application.get("/api/repos/{repo_id}", response_model=RepoSummary)
    def get_repo(repo_id: str) -> RepoSummary:
        return service.get_summary(repo_id)

    @application.delete("/api/repos/{repo_id}")
    def delete_repo(repo_id: str) -> dict[str, object]:
        deleted = service.delete_repo(repo_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Repository '{repo_id}' not found.")
        return {"deleted": True, "repo_id": repo_id}

    @application.get("/api/repos/{repo_id}/tree", response_model=TreeNode)
    def get_tree(repo_id: str) -> TreeNode:
        return service.get_tree(repo_id)

    @application.get("/api/repos/{repo_id}/graph", response_model=GraphResponse)
    def get_graph(
        repo_id: str,
        mode: Literal["files", "clusters"] = Query(default="files"),
        cluster: str | None = Query(default=None, max_length=256),
        language: str | None = Query(default=None, max_length=64),
        layer: str | None = Query(default=None, max_length=64),
        search: str | None = Query(default=None, max_length=256),
        hide_tests: bool = Query(default=False),
        limit: int = Query(default=250, ge=1, le=1000),
    ) -> GraphResponse:
        return service.get_graph(
            repo_id=repo_id,
            mode=mode,
            cluster=cluster,
            language=language,
            layer=layer,
            search=search,
            hide_tests=hide_tests,
            limit=limit,
        )

    @application.get("/api/repos/{repo_id}/file", response_model=FileDetailResponse)
    def get_file(
        repo_id: str,
        path: str = Query(..., min_length=1, max_length=512),
    ) -> FileDetailResponse:
        return service.get_file_detail(repo_id=repo_id, rel_path=path)

    @application.get("/api/repos/{repo_id}/search", response_model=SearchResponse)
    def search_repo(
        repo_id: str,
        q: str = Query(default="", max_length=256),
        kind: Literal["all", "file", "symbol", "code"] = Query(default="all"),
        limit: int = Query(default=60, ge=1, le=200),
    ) -> SearchResponse:
        return service.search_code(repo_id=repo_id, query=q, kind=kind, limit=limit)

    @application.get("/api/repos/{repo_id}/gps", response_model=GPSResponse)
    def get_gps(repo_id: str) -> GPSResponse:
        return service.get_gps(repo_id)

    @application.put(
        "/api/repos/{repo_id}/gps/checkpoints/{checkpoint_id}",
        response_model=GPSResponse,
    )
    def update_checkpoint(
        repo_id: str,
        checkpoint_id: str,
        body: CheckpointUpdate,
    ) -> GPSResponse:
        return service.update_gps_checkpoint(repo_id, checkpoint_id, body.completed)

    @application.get("/api/repos/{repo_id}/radar", response_model=RadarResponse)
    def get_radar(repo_id: str) -> RadarResponse:
        return service.get_radar(repo_id)

    @application.get("/api/repos/{repo_id}/heatmap", response_model=HeatmapResponse)
    def get_heatmap(repo_id: str) -> HeatmapResponse:
        return service.get_heatmap(repo_id)

    @application.get("/api/repos/{repo_id}/impact", response_model=ImpactResponse)
    def get_impact(
        repo_id: str,
        target_type: Literal["file", "symbol"] = Query(default="file"),
        target_id: str = Query(..., min_length=1),
        max_depth: int = Query(default=4, ge=1, le=8),
    ) -> ImpactResponse:
        return service.get_impact(
            repo_id=repo_id,
            target_type=target_type,
            target_id=target_id,
            max_depth=max_depth,
        )

    @application.get("/api/repos/{repo_id}/commits", response_model=list[CommitInfo])
    def get_commits(
        repo_id: str,
        limit: int = Query(default=25, ge=1, le=100),
    ) -> list[CommitInfo]:
        return service.list_commits(repo_id=repo_id, limit=limit)

    @application.post("/api/repos/{repo_id}/compare", response_model=CompareResponse)
    def compare_commits(repo_id: str, body: CompareRequest) -> CompareResponse:
        return service.compare_commits(
            repo_id=repo_id,
            base_ref=body.base_ref,
            head_ref=body.head_ref,
        )

    @application.get("/api/repos/{repo_id}/export")
    def export_report(
        repo_id: str,
        format: Literal["markdown", "json", "mermaid"] = Query(default="markdown"),
    ) -> Response:
        content, media_type, filename = service.export_report(repo_id, format)
        return Response(
            content=content,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    # Serve compiled frontend/dist SPA if available without intercepting /api/*
    dist_dir = _find_frontend_dist()
    if dist_dir is not None:
        index_html = dist_dir / "index.html"

        @application.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            if full_path == "api" or full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found.")
            if full_path:
                candidate = (dist_dir / full_path).resolve()
                try:
                    candidate.relative_to(dist_dir)
                except ValueError:
                    raise HTTPException(status_code=404, detail="Not found.")
                if candidate.is_file():
                    return FileResponse(str(candidate))
            return FileResponse(str(index_html))

    return application


app = create_app()
