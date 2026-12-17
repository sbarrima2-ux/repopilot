"""Shared Pydantic v2 data models defining RepoPilot's backend & API contract."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

AnalysisType = Literal["verified_static", "heuristic", "github_issue", "tier2_structural"]
ConfidenceTier = Literal["high", "medium", "uncertain"]
DifficultyLevel = Literal["starter", "intermediate", "advanced"]


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str = "0.1.1"
    tree_sitter_languages: list[str] = Field(default_factory=list)
    ai_enabled: bool = False


class AnalyzeRequest(BaseModel):
    source_type: Literal["local", "github"]
    source: str = Field(..., min_length=1, max_length=512)
    branch: str | None = Field(default=None, max_length=128)
    force_refresh: bool = False


class JobStatus(BaseModel):
    job_id: str
    status: Literal["queued", "running", "completed", "failed"]
    progress: int = 0
    stage: str = "queued"
    repo_id: str | None = None
    error: str | None = None


class SymbolInfo(BaseModel):
    id: str
    name: str
    kind: Literal["function", "async_function", "class", "method", "component", "interface", "type", "struct", "constant"]
    file_path: str
    start_line: int
    end_line: int
    complexity: int = 1
    has_docstring: bool = False
    exported: bool = True
    parent: str | None = None
    calls: list[str] = Field(default_factory=list)
    analysis_type: AnalysisType = "verified_static"


class ImportEdge(BaseModel):
    source_file: str
    target_file: str | None = None
    raw_specifier: str
    imported_names: list[str] = Field(default_factory=list)
    line: int = 1
    resolution: Literal["internal_verified", "internal_heuristic", "external", "unresolved"]
    analysis_type: AnalysisType = "verified_static"
    confidence: float = 1.0


class TodoItem(BaseModel):
    file_path: str
    line: int
    tag: str
    text: str


class FileRecord(BaseModel):
    path: str
    name: str
    directory: str
    language: str
    tier: Literal["tier1_ast", "tier2_structural", "metadata", "other"] = "other"
    parser_engine: str = "none"
    size_bytes: int = 0
    loc: int = 0
    blank_lines: int = 0
    comment_lines: int = 0
    complexity: int = 0
    max_symbol_complexity: int = 0
    symbol_count: int = 0
    documented_symbols: int = 0
    fan_in: int = 0
    fan_out: int = 0
    centrality: float = 0.0
    layer: str = "Core"
    cluster: str = "root"
    is_entry_point: bool = False
    is_test: bool = False
    is_config: bool = False
    is_doc: bool = False
    symbols: list[SymbolInfo] = Field(default_factory=list)
    imports: list[ImportEdge] = Field(default_factory=list)
    todos: list[TodoItem] = Field(default_factory=list)


class FrameworkDetection(BaseModel):
    name: str
    category: str
    evidence: list[str] = Field(default_factory=list)
    analysis_type: AnalysisType = "verified_static"


class LanguageStat(BaseModel):
    language: str
    files: int
    loc: int
    percentage: float
    tier: str


class DocHealth(BaseModel):
    has_readme: bool = False
    readme_path: str | None = None
    has_contributing: bool = False
    contributing_path: str | None = None
    has_license: bool = False
    license_path: str | None = None
    has_changelog: bool = False
    doc_files: list[str] = Field(default_factory=list)
    symbol_doc_coverage: float = 0.0
    score: int = 0


class ExternalDependency(BaseModel):
    name: str
    ecosystem: str
    version_spec: str | None = None
    manifest_path: str
    usage_count: int = 0


class RepoSummary(BaseModel):
    repo_id: str
    name: str
    source_type: Literal["local", "github"]
    source: str
    branch: str | None = None
    commit_sha: str | None = None
    analyzed_at: str
    analysis_time_ms: float
    total_files: int
    analyzed_code_files: int
    skipped_files: int = 0
    total_loc: int
    total_symbols: int
    total_internal_edges: int
    total_external_deps: int
    circular_dependencies: list[list[str]] = Field(default_factory=list)
    languages: list[LanguageStat] = Field(default_factory=list)
    frameworks: list[FrameworkDetection] = Field(default_factory=list)
    doc_health: DocHealth = Field(default_factory=DocHealth)
    external_dependencies: list[ExternalDependency] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    is_git_repo: bool = False
    github_url: str | None = None


class TreeNode(BaseModel):
    name: str
    path: str
    type: Literal["dir", "file"]
    language: str | None = None
    loc: int = 0
    complexity: int = 0
    layer: str | None = None
    is_entry_point: bool = False
    children: list[TreeNode] = Field(default_factory=list)


class GraphNode(BaseModel):
    id: str
    label: str
    node_type: Literal["file", "cluster"]
    path: str
    language: str = "Mixed"
    layer: str = "Core"
    cluster: str = "root"
    loc: int = 0
    complexity: int = 0
    symbol_count: int = 0
    fan_in: int = 0
    fan_out: int = 0
    is_entry_point: bool = False
    is_test: bool = False
    file_count: int = 1
    x: float = 0.0
    y: float = 0.0
    analysis_type: AnalysisType = "verified_static"


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    label: str = ""
    weight: int = 1
    resolution: Literal["internal_verified", "internal_heuristic", "cluster_aggregate"] = "internal_verified"
    analysis_type: AnalysisType = "verified_static"
    confidence: float = 1.0
    is_cycle: bool = False


class GraphResponse(BaseModel):
    repo_id: str
    mode: Literal["files", "clusters"]
    total_nodes: int
    returned_nodes: int
    truncated: bool = False
    clusters: list[str] = Field(default_factory=list)
    layers: list[str] = Field(default_factory=list)
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    cycles: list[list[str]] = Field(default_factory=list)


class FileDetailResponse(BaseModel):
    file: FileRecord
    content: str
    truncated: bool = False
    stale: bool = False
    stale_reason: str | None = None
    dependents: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)


class SearchMatch(BaseModel):
    kind: Literal["file", "symbol", "code"]
    file_path: str
    line: int | None = None
    name: str
    snippet: str
    language: str = ""
    symbol_kind: str | None = None


class SearchResponse(BaseModel):
    query: str
    total: int
    matches: list[SearchMatch] = Field(default_factory=list)


class GPSEvidence(BaseModel):
    file_path: str
    line: int | None = None
    snippet: str
    reason: str


class GPSLandmark(BaseModel):
    category: Literal["entry_points", "connectors", "business_logic", "interface", "tests", "configuration"]
    title: str
    description: str
    files: list[str] = Field(default_factory=list)
    evidence: list[GPSEvidence] = Field(default_factory=list)
    analysis_type: AnalysisType = "verified_static"


class GPSCheckpoint(BaseModel):
    id: str
    step: int
    title: str
    category: str
    file_path: str
    start_line: int = 1
    end_line: int = 40
    focus_symbols: list[str] = Field(default_factory=list)
    summary: str
    why_read: str
    evidence: list[GPSEvidence] = Field(default_factory=list)
    next_files: list[str] = Field(default_factory=list)
    analysis_type: AnalysisType = "verified_static"
    completed: bool = False


class GPSResponse(BaseModel):
    repo_id: str
    completed_count: int
    total_checkpoints: int
    landmarks: list[GPSLandmark] = Field(default_factory=list)
    route: list[GPSCheckpoint] = Field(default_factory=list)


class CheckpointUpdate(BaseModel):
    completed: bool


class RadarOpportunity(BaseModel):
    id: str
    category: Literal["good_first_issue", "missing_docs", "untested_module", "high_complexity", "todo_comment"]
    title: str
    description: str
    difficulty: DifficultyLevel
    impact: Literal["low", "medium", "high"]
    file_path: str | None = None
    line: int | None = None
    symbol_name: str | None = None
    url: str | None = None
    evidence: str
    analysis_type: AnalysisType
    note: str = ""


class ProjectConvention(BaseModel):
    name: str
    detail: str
    evidence_path: str


class RadarResponse(BaseModel):
    repo_id: str
    total_opportunities: int
    by_difficulty: dict[str, int] = Field(default_factory=dict)
    by_category: dict[str, int] = Field(default_factory=dict)
    conventions: list[ProjectConvention] = Field(default_factory=list)
    contributing_guide_path: str | None = None
    opportunities: list[RadarOpportunity] = Field(default_factory=list)


class HeatmapFile(BaseModel):
    path: str
    language: str
    layer: str
    cluster: str
    loc: int
    complexity: int
    max_symbol_complexity: int
    fan_in: int
    fan_out: int
    hotspot_score: float
    risk_level: Literal["low", "moderate", "high", "critical"]


class HeatmapFunction(BaseModel):
    id: str
    name: str
    kind: str
    file_path: str
    start_line: int
    end_line: int
    complexity: int
    loc: int
    has_docstring: bool


class HeatmapResponse(BaseModel):
    repo_id: str
    files: list[HeatmapFile] = Field(default_factory=list)
    top_functions: list[HeatmapFunction] = Field(default_factory=list)
    max_complexity: int = 0
    avg_complexity: float = 0.0


class ImpactedItem(BaseModel):
    file_path: str
    layer: str
    language: str
    depth: int
    relationship: Literal["direct", "indirect"]
    confidence: float
    confidence_tier: ConfidenceTier
    analysis_type: AnalysisType
    paths: list[list[str]] = Field(default_factory=list)
    is_test: bool = False
    is_entry_point: bool = False


class ImpactResponse(BaseModel):
    repo_id: str
    target_type: Literal["file", "symbol"]
    target_id: str
    target_file: str
    target_label: str
    direct_count: int
    indirect_count: int
    total_impacted: int
    affected_tests: list[str] = Field(default_factory=list)
    touches_entry_point: bool = False
    in_cycle: bool = False
    risk_level: Literal["low", "moderate", "high", "critical"] = "low"
    impacted: list[ImpactedItem] = Field(default_factory=list)
    subgraph_nodes: list[GraphNode] = Field(default_factory=list)
    subgraph_edges: list[GraphEdge] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class CommitInfo(BaseModel):
    sha: str
    short_sha: str
    message: str
    author: str
    date: str


class CompareRequest(BaseModel):
    base_ref: str = Field(..., min_length=1, max_length=128)
    head_ref: str = Field(..., min_length=1, max_length=128)


class CompareResponse(BaseModel):
    repo_id: str
    base_ref: str
    head_ref: str
    files_added: list[str] = Field(default_factory=list)
    files_removed: list[str] = Field(default_factory=list)
    files_modified: list[str] = Field(default_factory=list)
    edges_added: list[dict[str, str]] = Field(default_factory=list)
    edges_removed: list[dict[str, str]] = Field(default_factory=list)
    complexity_delta: int = 0
    loc_delta: int = 0
    symbol_delta: int = 0
    summary: str = ""
    details: dict[str, Any] = Field(default_factory=dict)


class RepoListItem(BaseModel):
    repo_id: str
    name: str
    source_type: Literal["local", "github"]
    source: str
    analyzed_at: str
    total_files: int
    total_loc: int
    primary_language: str
