"""End-to-end RepoPilot analysis pipeline, query service, and async background job manager."""

from __future__ import annotations

import hashlib
import os
import shutil
import threading
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Literal

from repopilot.analyzer.change_impact import (
    compare_commits as run_compare_commits,
    compute_change_impact,
    list_git_commits,
)
from repopilot.analyzer.codebase_gps import build_codebase_gps
from repopilot.analyzer.contribution_radar import build_contribution_radar
from repopilot.analyzer.exporter import export_json, export_markdown, export_mermaid
from repopilot.analyzer.graph_engine import (
    build_graph_response,
    build_heatmap_response,
    enrich_files_and_build_graph,
)
from repopilot.analyzer.ingestion import (
    ingest_github_repo,
    ingest_local_repo,
    walk_local_directory,
)
from repopilot.analyzer.language import (
    compute_doc_health,
    detect_frameworks,
    detect_language,
    is_config_file,
    is_doc_file,
    is_test_file,
    parse_external_dependencies,
    should_skip_dir,
    should_skip_file,
)
from repopilot.analyzer.parsers import parse_file
from repopilot.analyzer.resolver import ImportResolver
from repopilot.config import Settings
from repopilot.models import (
    AnalyzeRequest,
    CommitInfo,
    CompareResponse,
    FileDetailResponse,
    FileRecord,
    GPSResponse,
    GraphResponse,
    HeatmapResponse,
    ImpactResponse,
    JobStatus,
    LanguageStat,
    RadarResponse,
    RepoListItem,
    RepoSummary,
    SearchMatch,
    SearchResponse,
    TreeNode,
)
from repopilot.security import (
    SecurityValidationError,
    redact_secrets,
    safe_resolve_repo_file,
    validate_git_ref,
    validate_github_url,
    validate_local_path,
)
from repopilot.storage import RepoStorage


class AnalysisNotFoundError(KeyError):
    """Raised when a requested repo_id, file, or symbol does not exist."""


class JobQueueFullError(RuntimeError):
    """Raised when the async analysis queue reaches its configured active job limit."""


class ServiceShutdownError(RuntimeError):
    """Raised when a request attempts to submit work while the service is shutting down."""


def _compute_repo_id(source_type: str, canonical_source: str, branch: str | None) -> str:
    raw = f"{source_type}:{canonical_source}:{branch or ''}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _compute_local_fingerprint(repo_root: Path, settings: Settings) -> str:
    """Compute a fast deterministic workspace fingerprint for local cache freshness checks."""
    root_real = Path(os.path.realpath(repo_root))
    hasher = hashlib.sha256()

    # Include git HEAD state when present so branch switches or new commits invalidate cache
    git_head = root_real / ".git" / "HEAD"
    if git_head.is_file():
        try:
            head_text = git_head.read_text(encoding="utf-8", errors="replace").strip()
            hasher.update(f"HEAD:{head_text}\n".encode("utf-8"))
            if head_text.startswith("ref:"):
                ref_rel = head_text.split(":", 1)[1].strip()
                ref_file = root_real / ".git" / ref_rel
                if ref_file.is_file():
                    hasher.update(ref_file.read_bytes()[:128])
        except OSError:
            pass

    seen = 0
    for dirpath, dirnames, filenames in os.walk(root_real, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if not should_skip_dir(d))
        cur_dir = Path(dirpath)
        for fname in sorted(filenames):
            fpath = cur_dir / fname
            if fpath.is_symlink():
                continue
            try:
                rel = fpath.relative_to(root_real).as_posix()
            except ValueError:
                continue
            if should_skip_file(rel):
                continue
            try:
                st = fpath.stat()
            except OSError:
                continue
            if st.st_size > settings.max_file_bytes:
                continue
            hasher.update(f"{rel}\0{st.st_size}\0{st.st_mtime_ns}\n".encode("utf-8"))
            seen += 1
            if seen >= settings.max_files:
                hasher.update(b"__CAP__")
                return hasher.hexdigest()
    return hasher.hexdigest()


def _analyze_snapshot_files(
    raw_files: dict[str, tuple[int, str]],
) -> tuple[list[FileRecord], dict[str, str], dict[str, bool], list[Any], list[Any]]:
    """Run deterministic language detection, parsing, dependency parsing, and import resolution."""
    file_contents = {path: text for path, (_, text) in raw_files.items()}
    all_paths = sorted(raw_files.keys())

    external_deps = parse_external_dependencies(file_contents)
    frameworks = detect_frameworks(all_paths, external_deps)
    resolver = ImportResolver(all_paths, file_contents, external_deps)

    file_records: list[FileRecord] = []
    main_guards: dict[str, bool] = {}
    ext_usage: Counter[str] = Counter()

    for rel_path in all_paths:
        size_bytes, text = raw_files[rel_path]
        lang, tier = detect_language(rel_path, text[:256])
        parsed = parse_file(rel_path, text, lang, tier)
        imports = resolver.resolve_file_imports(rel_path, lang, parsed.raw_imports)

        for imp in imports:
            if imp.resolution == "external":
                pkg = imp.raw_specifier
                if pkg.startswith("@"):
                    pkg = "/".join(pkg.split("/")[:2])
                else:
                    pkg = pkg.split("/", 1)[0].split(".", 1)[0]
                ext_usage[pkg.lower()] += 1
                ext_usage[pkg.lower().replace("_", "-")] += 1

        p = PurePosixPath(rel_path)
        directory = "" if str(p.parent) == "." else str(p.parent)
        doc_syms = sum(
            1
            for s in parsed.symbols
            if s.has_docstring and s.kind in ("function", "async_function", "class", "method", "component", "interface")
        )
        main_guards[rel_path] = parsed.has_main_guard

        file_records.append(
            FileRecord(
                path=rel_path,
                name=p.name,
                directory=directory,
                language=lang,
                tier=tier,
                parser_engine=parsed.parser_engine,
                size_bytes=size_bytes,
                loc=parsed.loc,
                blank_lines=parsed.blank_lines,
                comment_lines=parsed.comment_lines,
                complexity=parsed.complexity,
                max_symbol_complexity=parsed.max_symbol_complexity,
                symbol_count=len(parsed.symbols),
                documented_symbols=doc_syms,
                is_test=is_test_file(rel_path),
                is_config=is_config_file(rel_path),
                is_doc=is_doc_file(rel_path),
                symbols=parsed.symbols,
                imports=imports,
                todos=parsed.todos,
            )
        )

    for dep in external_deps:
        dep.usage_count = max(
            ext_usage.get(dep.name.lower(), 0),
            ext_usage.get(dep.name.lower().replace("-", "_"), 0),
        )

    return file_records, file_contents, main_guards, external_deps, frameworks


class RepoPilotService:
    """Core orchestrator for analyzing, caching, querying, and exporting repositories."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings.from_env()
        self.settings.ensure_dirs()
        self.storage = RepoStorage(self.settings.db_path)
        self._executor = ThreadPoolExecutor(
            max_workers=max(1, self.settings.max_concurrent_jobs),
            thread_name_prefix="repopilot-job",
        )
        self._jobs: dict[str, JobStatus] = {}
        self._job_timestamps: dict[str, float] = {}
        self._jobs_lock = threading.Lock()
        self._repo_locks: dict[str, threading.Lock] = {}
        self._repo_locks_guard = threading.Lock()
        self._shutting_down = False

    def close(self) -> None:
        """Gracefully stop accepting background jobs and shut down worker threads."""
        with self._jobs_lock:
            if self._shutting_down:
                return
            self._shutting_down = True
        self._executor.shutdown(wait=True, cancel_futures=True)

    def _get_repo_lock(self, repo_id: str) -> threading.Lock:
        with self._repo_locks_guard:
            lock = self._repo_locks.get(repo_id)
            if lock is None:
                lock = threading.Lock()
                self._repo_locks[repo_id] = lock
            return lock

    def _prune_jobs_locked(self) -> None:
        now = time.monotonic()
        terminal_ids = [
            jid
            for jid, st in self._jobs.items()
            if st.status in ("completed", "failed")
        ]
        # Remove expired terminal jobs
        for jid in terminal_ids:
            ts = self._job_timestamps.get(jid, 0.0)
            if (now - ts) > self.settings.job_retention_seconds:
                self._jobs.pop(jid, None)
                self._job_timestamps.pop(jid, None)

        # Enforce max_retained_jobs cap by evicting oldest terminal jobs
        if len(self._jobs) > self.settings.max_retained_jobs:
            remaining_terminal = sorted(
                (
                    (self._job_timestamps.get(jid, 0.0), jid)
                    for jid, st in self._jobs.items()
                    if st.status in ("completed", "failed")
                )
            )
            excess = len(self._jobs) - self.settings.max_retained_jobs
            for _, jid in remaining_terminal[:excess]:
                self._jobs.pop(jid, None)
                self._job_timestamps.pop(jid, None)

    def _is_local_root_authorized(self, source_type: str, local_root_str: str) -> bool:
        """Enforce REPOPILOT_ALLOWED_ROOTS for local repos and cache containment for GitHub repos."""
        if not local_root_str:
            return False
        root_real = Path(os.path.realpath(local_root_str))
        if source_type == "github":
            gh_cache_real = Path(os.path.realpath(self.settings.cache_dir / "github"))
            try:
                root_real.relative_to(gh_cache_real)
                return True
            except ValueError:
                return False
        if not self.settings.allowed_roots:
            return True
        for allowed in self.settings.allowed_roots:
            allowed_real = Path(os.path.realpath(allowed))
            try:
                root_real.relative_to(allowed_real)
                return True
            except ValueError:
                continue
        return False

    def _authorize_payload(self, payload: dict[str, Any]) -> None:
        summary_data = payload.get("summary") or {}
        source_type = str(summary_data.get("source_type") or "local")
        local_root = str(payload.get("local_root") or "")
        if not self._is_local_root_authorized(source_type, local_root):
            raise SecurityValidationError(
                "Repository is outside configured REPOPILOT_ALLOWED_ROOTS."
            )

    def _canonicalize_request(self, req: AnalyzeRequest) -> tuple[str, str | None]:
        if req.source_type == "local":
            resolved = validate_local_path(req.source, allowed_roots=self.settings.allowed_roots)
            branch = validate_git_ref(req.branch) if req.branch else None
            return str(resolved), branch
        owner, repo = validate_github_url(req.source)
        branch = validate_git_ref(req.branch) if req.branch else None
        return f"https://github.com/{owner}/{repo}", branch

    def analyze_repo(
        self,
        req: AnalyzeRequest,
        progress_cb: Callable[[int, str], None] | None = None,
    ) -> RepoSummary:
        """Analyze a local or public GitHub repository end-to-end and persist results in SQLite."""
        t0 = time.perf_counter()
        # Security: enforce URL/path + REPOPILOT_ALLOWED_ROOTS BEFORE touching cache or repo locks
        canonical_source, clean_branch = self._canonicalize_request(req)
        repo_id = _compute_repo_id(req.source_type, canonical_source, clean_branch)

        with self._get_repo_lock(repo_id):
            live_fingerprint: str | None = None
            if req.source_type == "local":
                live_fingerprint = _compute_local_fingerprint(Path(canonical_source), self.settings)

            if not req.force_refresh:
                cached = self.storage.get_analysis(repo_id)
                if cached is not None:
                    self._authorize_payload(cached)
                    local_root = cached.get("local_root")
                    if local_root and Path(local_root).is_dir():
                        cached_fp = cached.get("source_fingerprint")
                        if req.source_type != "local" or (
                            cached_fp is not None and cached_fp == live_fingerprint
                        ):
                            if progress_cb:
                                progress_cb(100, "loaded_from_cache")
                            return RepoSummary.model_validate(cached["summary"])

            if progress_cb:
                progress_cb(15, "ingesting_repository")

            if req.source_type == "local":
                ingested = ingest_local_repo(canonical_source, self.settings)
                live_fingerprint = _compute_local_fingerprint(ingested.local_root, self.settings)
            else:
                ingested = ingest_github_repo(canonical_source, clean_branch, self.settings)

            if progress_cb:
                progress_cb(45, "parsing_ast_and_imports")

            files, file_contents, main_guards, external_deps, frameworks = _analyze_snapshot_files(
                ingested.files
            )

            if progress_cb:
                progress_cb(70, "building_dependency_graph")

            graph, cycles = enrich_files_and_build_graph(files, file_contents, main_guards)

            if progress_cb:
                progress_cb(85, "generating_gps_radar_heatmap")

            doc_health = compute_doc_health(files)
            existing_progress = self.storage.get_gps_progress(repo_id)
            gps = build_codebase_gps(repo_id, files, file_contents, progress_map=existing_progress)
            radar = build_contribution_radar(
                repo_id, files, file_contents, github_issues=ingested.github_issues
            )
            heatmap = build_heatmap_response(repo_id, files)

            # Language statistics
            lang_files: Counter[str] = Counter()
            lang_loc: Counter[str] = Counter()
            lang_tier: dict[str, str] = {}
            for f in files:
                lang_files[f.language] += 1
                lang_loc[f.language] += f.loc
                lang_tier[f.language] = f.tier

            total_loc = sum(f.loc for f in files)
            languages: list[LanguageStat] = []
            for lang, count in sorted(lang_files.items(), key=lambda kv: (-lang_loc[kv[0]], -kv[1], kv[0])):
                loc = lang_loc[lang]
                pct = round((loc / total_loc) * 100.0, 1) if total_loc > 0 else 0.0
                languages.append(
                    LanguageStat(
                        language=lang,
                        files=count,
                        loc=loc,
                        percentage=pct,
                        tier=lang_tier.get(lang, "other"),
                    )
                )

            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            analyzed_at = datetime.now(timezone.utc).isoformat()

            summary = RepoSummary(
                repo_id=repo_id,
                name=ingested.name,
                source_type=ingested.source_type,
                source=ingested.source,
                branch=ingested.branch,
                commit_sha=ingested.commit_sha,
                analyzed_at=analyzed_at,
                analysis_time_ms=elapsed_ms,
                total_files=len(files),
                analyzed_code_files=sum(1 for f in files if f.tier in ("tier1_ast", "tier2_structural")),
                skipped_files=ingested.skipped_files,
                total_loc=total_loc,
                total_symbols=sum(f.symbol_count for f in files),
                total_internal_edges=graph.number_of_edges(),
                total_external_deps=len(external_deps),
                circular_dependencies=cycles,
                languages=languages,
                frameworks=frameworks,
                doc_health=doc_health,
                external_dependencies=external_deps,
                warnings=ingested.warnings,
                is_git_repo=ingested.is_git_repo,
                github_url=ingested.github_url,
            )

            file_hashes = {
                rel: hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
                for rel, text in file_contents.items()
            }

            payload = {
                "summary": summary.model_dump(),
                "files": [f.model_dump() for f in files],
                "cycles": cycles,
                "gps": gps.model_dump(),
                "radar": radar.model_dump(),
                "heatmap": heatmap.model_dump(),
                "github_commits": [c.model_dump() for c in ingested.github_commits],
                "source_fingerprint": live_fingerprint,
                "file_hashes": file_hashes,
            }

            if progress_cb:
                progress_cb(95, "saving_cache")

            self.storage.save_analysis(
                repo_id=repo_id,
                summary=summary,
                local_root=str(ingested.local_root),
                analysis_payload=payload,
            )

            if progress_cb:
                progress_cb(100, "completed")

            return summary

    def start_async_analysis(self, req: AnalyzeRequest) -> JobStatus:
        """Validate request upfront, enforce queue limits, and launch background analysis job."""
        self._canonicalize_request(req)
        with self._jobs_lock:
            if self._shutting_down:
                raise ServiceShutdownError("RepoPilot is shutting down and not accepting new jobs.")
            self._prune_jobs_locked()
            active_count = sum(
                1 for st in self._jobs.values() if st.status in ("queued", "running")
            )
            if active_count >= self.settings.max_queued_jobs:
                raise JobQueueFullError(
                    f"Analysis job queue is full ({self.settings.max_queued_jobs} active jobs). Retry shortly."
                )
            job_id = uuid.uuid4().hex[:12]
            status = JobStatus(job_id=job_id, status="queued", progress=0, stage="queued")
            self._jobs[job_id] = status
            self._job_timestamps[job_id] = time.monotonic()

        def _update(progress: int, stage: str) -> None:
            with self._jobs_lock:
                cur = self._jobs.get(job_id)
                if cur is not None:
                    cur.status = "running"
                    cur.progress = progress
                    cur.stage = stage
                    self._job_timestamps[job_id] = time.monotonic()

        def _runner() -> None:
            try:
                _update(5, "starting")
                summary = self.analyze_repo(req, progress_cb=_update)
                with self._jobs_lock:
                    cur = self._jobs.get(job_id)
                    if cur is not None:
                        cur.status = "completed"
                        cur.progress = 100
                        cur.stage = "completed"
                        cur.repo_id = summary.repo_id
                        self._job_timestamps[job_id] = time.monotonic()
                    self._prune_jobs_locked()
            except Exception as exc:
                with self._jobs_lock:
                    cur = self._jobs.get(job_id)
                    if cur is not None:
                        cur.status = "failed"
                        cur.stage = "failed"
                        cur.error = redact_secrets(str(exc))
                        self._job_timestamps[job_id] = time.monotonic()
                    self._prune_jobs_locked()

        try:
            self._executor.submit(_runner)
        except RuntimeError as exc:
            with self._jobs_lock:
                self._jobs.pop(job_id, None)
                self._job_timestamps.pop(job_id, None)
            raise ServiceShutdownError("RepoPilot worker pool is shut down.") from exc
        return status.model_copy()

    def get_job(self, job_id: str) -> JobStatus | None:
        with self._jobs_lock:
            job = self._jobs.get(job_id)
            return job.model_copy() if job is not None else None

    def _load_payload(self, repo_id: str) -> dict[str, Any]:
        payload = self.storage.get_analysis(repo_id)
        if payload is None:
            raise AnalysisNotFoundError(f"Repository '{repo_id}' not found.")
        self._authorize_payload(payload)
        return payload

    def _load_files(self, payload: dict[str, Any]) -> list[FileRecord]:
        return [FileRecord.model_validate(item) for item in payload.get("files", [])]

    def list_repos(self) -> list[RepoListItem]:
        records = self.storage.list_repo_records()
        return [
            item
            for item, local_root in records
            if self._is_local_root_authorized(item.source_type, local_root)
        ]

    def get_summary(self, repo_id: str) -> RepoSummary:
        payload = self._load_payload(repo_id)
        return RepoSummary.model_validate(payload["summary"])

    def delete_repo(self, repo_id: str) -> bool:
        payload = self.storage.get_analysis(repo_id)
        if payload is None:
            return False
        self._authorize_payload(payload)
        summary_data = payload.get("summary") or {}
        source_type = str(summary_data.get("source_type") or "local")
        local_root = str(payload.get("local_root") or "")
        deleted = self.storage.delete_repo(repo_id)
        if deleted and source_type == "github" and local_root:
            if self.storage.count_local_root_refs(local_root) == 0:
                gh_cache_real = Path(os.path.realpath(self.settings.cache_dir / "github"))
                target_real = Path(os.path.realpath(local_root))
                try:
                    target_real.relative_to(gh_cache_real)
                    if target_real != gh_cache_real and target_real.exists():
                        shutil.rmtree(target_real, ignore_errors=True)
                except ValueError:
                    pass
        return deleted

    def get_tree(self, repo_id: str) -> TreeNode:
        payload = self._load_payload(repo_id)
        summary = RepoSummary.model_validate(payload["summary"])
        files = self._load_files(payload)

        root = TreeNode(name=summary.name, path="", type="dir", children=[])
        dir_nodes: dict[str, TreeNode] = {"": root}

        def _get_or_create_dir(dir_path: str) -> TreeNode:
            if dir_path in dir_nodes:
                return dir_nodes[dir_path]
            parent_path = str(PurePosixPath(dir_path).parent)
            if parent_path == ".":
                parent_path = ""
            parent_node = _get_or_create_dir(parent_path)
            node = TreeNode(
                name=PurePosixPath(dir_path).name,
                path=dir_path,
                type="dir",
                children=[],
            )
            parent_node.children.append(node)
            dir_nodes[dir_path] = node
            return node

        for rec in files:
            parent_node = _get_or_create_dir(rec.directory)
            parent_node.children.append(
                TreeNode(
                    name=rec.name,
                    path=rec.path,
                    type="file",
                    language=rec.language,
                    loc=rec.loc,
                    complexity=rec.complexity,
                    layer=rec.layer,
                    is_entry_point=rec.is_entry_point,
                )
            )

        def _rollup_and_sort(node: TreeNode) -> tuple[int, int]:
            if node.type == "file":
                return node.loc, node.complexity
            total_loc = 0
            total_comp = 0
            for child in node.children:
                c_loc, c_comp = _rollup_and_sort(child)
                total_loc += c_loc
                total_comp += c_comp
            node.loc = total_loc
            node.complexity = total_comp
            node.children.sort(key=lambda c: (0 if c.type == "dir" else 1, c.name.lower()))
            return total_loc, total_comp

        _rollup_and_sort(root)
        return root

    def get_graph(
        self,
        repo_id: str,
        mode: Literal["files", "clusters"] = "files",
        cluster: str | None = None,
        language: str | None = None,
        layer: str | None = None,
        search: str | None = None,
        hide_tests: bool = False,
        limit: int = 250,
    ) -> GraphResponse:
        payload = self._load_payload(repo_id)
        files = self._load_files(payload)
        cycles = payload.get("cycles", [])
        return build_graph_response(
            repo_id=repo_id,
            files=files,
            cycles=cycles,
            mode=mode,
            cluster_filter=cluster,
            language_filter=language,
            layer_filter=layer,
            search_filter=search,
            hide_tests=hide_tests,
            limit=max(1, min(limit, 1000)),
        )

    def get_file_detail(self, repo_id: str, rel_path: str) -> FileDetailResponse:
        payload = self._load_payload(repo_id)
        files = self._load_files(payload)
        file_map = {f.path: f for f in files}

        # Validate path safely before anything else
        local_root = Path(payload["local_root"])
        resolved = safe_resolve_repo_file(local_root, rel_path)
        norm_rel = rel_path.replace("\\", "/").lstrip("/")

        rec = file_map.get(norm_rel)
        if rec is None:
            raise AnalysisNotFoundError(f"File '{rel_path}' not found in repository analysis.")
        if not resolved.exists() or not resolved.is_file():
            raise AnalysisNotFoundError(f"File '{rel_path}' is no longer available on disk.")

        with open(resolved, "rb") as fh:
            raw = fh.read(self.settings.max_preview_bytes + 1)
        truncated = len(raw) > self.settings.max_preview_bytes
        if truncated:
            raw = raw[: self.settings.max_preview_bytes]
        content = raw.decode("utf-8", errors="replace")

        stale = False
        stale_reason: str | None = None
        stored_hashes = payload.get("file_hashes") or {}
        expected_hash = stored_hashes.get(rec.path)
        if expected_hash and not truncated:
            live_hash = hashlib.sha256(content.encode("utf-8", errors="replace")).hexdigest()
            if live_hash != expected_hash:
                stale = True
                stale_reason = (
                    "Source file changed on disk since this analysis was recorded. "
                    "Re-analyze or refresh the repository to update symbols and dependencies."
                )

        dependencies = sorted(
            {
                imp.target_file
                for imp in rec.imports
                if imp.resolution in ("internal_verified", "internal_heuristic") and imp.target_file
            }
        )
        dependents = sorted(
            {
                other.path
                for other in files
                if any(
                    imp.target_file == rec.path
                    and imp.resolution in ("internal_verified", "internal_heuristic")
                    for imp in other.imports
                )
            }
        )

        return FileDetailResponse(
            file=rec,
            content=content,
            truncated=truncated,
            stale=stale,
            stale_reason=stale_reason,
            dependents=dependents,
            dependencies=dependencies,
        )

    def search_code(
        self,
        repo_id: str,
        query: str,
        kind: Literal["all", "file", "symbol", "code"] = "all",
        limit: int = 60,
    ) -> SearchResponse:
        q = query.strip()
        if not q:
            return SearchResponse(query=query, total=0, matches=[])
        q_low = q.lower()
        payload = self._load_payload(repo_id)
        files = self._load_files(payload)
        local_root = Path(payload["local_root"])
        matches: list[SearchMatch] = []

        if kind in ("all", "file"):
            for rec in files:
                if q_low in rec.path.lower() or q_low in rec.name.lower():
                    matches.append(
                        SearchMatch(
                            kind="file",
                            file_path=rec.path,
                            line=None,
                            name=rec.name,
                            snippet=f"{rec.path} ({rec.language}, {rec.loc} LOC, {rec.layer})",
                            language=rec.language,
                        )
                    )

        if kind in ("all", "symbol"):
            for rec in files:
                for sym in rec.symbols:
                    qual = f"{sym.parent}.{sym.name}" if sym.parent else sym.name
                    if q_low in qual.lower():
                        matches.append(
                            SearchMatch(
                                kind="symbol",
                                file_path=rec.path,
                                line=sym.start_line,
                                name=qual,
                                snippet=f"{sym.kind} {qual} (complexity {sym.complexity}) in {rec.path}:{sym.start_line}",
                                language=rec.language,
                                symbol_kind=sym.kind,
                            )
                        )

        if kind in ("all", "code") and local_root.is_dir():
            remaining_budget = limit - len(matches) if kind == "all" else limit
            if remaining_budget > 0:
                code_budget = remaining_budget
                code_hits = 0
                for rec in files:
                    if code_hits >= code_budget:
                        break
                    try:
                        resolved = safe_resolve_repo_file(local_root, rec.path)
                        if not resolved.is_file():
                            continue
                        with open(resolved, "rb") as fh:
                            text = fh.read(self.settings.max_file_bytes).decode(
                                "utf-8", errors="replace"
                            )
                    except (SecurityValidationError, OSError):
                        continue
                    for line_idx, line in enumerate(text.splitlines(), start=1):
                        if q_low in line.lower():
                            matches.append(
                                SearchMatch(
                                    kind="code",
                                    file_path=rec.path,
                                    line=line_idx,
                                    name=rec.name,
                                    snippet=line.strip()[:200],
                                    language=rec.language,
                                )
                            )
                            code_hits += 1
                            if code_hits >= code_budget:
                                break

        total = len(matches)
        return SearchResponse(query=query, total=total, matches=matches[:limit])

    def get_gps(self, repo_id: str) -> GPSResponse:
        payload = self._load_payload(repo_id)
        gps = GPSResponse.model_validate(payload["gps"])
        progress = self.storage.get_gps_progress(repo_id)
        for cp in gps.route:
            cp.completed = bool(progress.get(cp.id, False))
        gps.completed_count = sum(1 for cp in gps.route if cp.completed)
        gps.total_checkpoints = len(gps.route)
        return gps

    def update_gps_checkpoint(
        self, repo_id: str, checkpoint_id: str, completed: bool
    ) -> GPSResponse:
        gps = self.get_gps(repo_id)
        valid_ids = {cp.id for cp in gps.route}
        if checkpoint_id not in valid_ids:
            raise AnalysisNotFoundError(f"Checkpoint '{checkpoint_id}' not found for repo '{repo_id}'.")
        self.storage.set_gps_checkpoint(repo_id, checkpoint_id, completed)
        return self.get_gps(repo_id)

    def get_radar(self, repo_id: str) -> RadarResponse:
        payload = self._load_payload(repo_id)
        return RadarResponse.model_validate(payload["radar"])

    def get_heatmap(self, repo_id: str) -> HeatmapResponse:
        payload = self._load_payload(repo_id)
        return HeatmapResponse.model_validate(payload["heatmap"])

    def get_impact(
        self,
        repo_id: str,
        target_type: Literal["file", "symbol"],
        target_id: str,
        max_depth: int = 4,
    ) -> ImpactResponse:
        payload = self._load_payload(repo_id)
        files = self._load_files(payload)
        cycles = payload.get("cycles", [])
        try:
            return compute_change_impact(
                repo_id=repo_id,
                files=files,
                cycles=cycles,
                target_type=target_type,
                target_id=target_id,
                max_depth=max_depth,
            )
        except KeyError as exc:
            raise AnalysisNotFoundError(str(exc)) from exc

    def list_commits(self, repo_id: str, limit: int = 25) -> list[CommitInfo]:
        payload = self._load_payload(repo_id)
        local_root = Path(payload["local_root"])
        if (local_root / ".git").exists():
            return list_git_commits(local_root, limit=limit)
        return [CommitInfo.model_validate(c) for c in payload.get("github_commits", [])][:limit]

    def compare_commits(
        self, repo_id: str, base_ref: str, head_ref: str
    ) -> CompareResponse:
        payload = self._load_payload(repo_id)
        local_root = Path(payload["local_root"])

        def _snapshot_analyzer(snap_dir: Path) -> tuple[list[FileRecord], dict[str, str]]:
            raw_files, _, _ = walk_local_directory(snap_dir, self.settings)
            flist, fcontents, mguards, _, _ = _analyze_snapshot_files(raw_files)
            enrich_files_and_build_graph(flist, fcontents, mguards)
            return flist, fcontents

        return run_compare_commits(
            repo_id=repo_id,
            repo_root=local_root,
            base_ref=base_ref,
            head_ref=head_ref,
            snapshot_analyzer=_snapshot_analyzer,
            max_files=self.settings.max_files,
            max_total_bytes=self.settings.max_archive_bytes,
            max_file_bytes=self.settings.max_file_bytes,
        )

    def export_report(
        self, repo_id: str, fmt: Literal["markdown", "json", "mermaid"]
    ) -> tuple[str, str, str]:
        summary = self.get_summary(repo_id)
        graph = self.get_graph(repo_id, mode="files", limit=120)
        gps = self.get_gps(repo_id)
        radar = self.get_radar(repo_id)
        heatmap = self.get_heatmap(repo_id)

        import re as _re

        safe_name = _re.sub(r"[^A-Za-z0-9._-]", "_", summary.name).strip("._") or "repopilot"
        if fmt == "mermaid":
            return export_mermaid(graph), "text/plain; charset=utf-8", f"{safe_name}-architecture.mmd"
        if fmt == "json":
            return (
                export_json(summary, graph, gps, radar, heatmap),
                "application/json; charset=utf-8",
                f"{safe_name}-report.json",
            )
        return (
            export_markdown(summary, graph, gps, radar, heatmap),
            "text/markdown; charset=utf-8",
            f"{safe_name}-report.md",
        )
