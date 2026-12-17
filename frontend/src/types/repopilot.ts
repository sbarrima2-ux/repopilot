export type AnalysisType = "verified_static" | "heuristic" | "github_issue" | "tier2_structural";
export type ConfidenceTier = "high" | "medium" | "uncertain";
export type DifficultyLevel = "starter" | "intermediate" | "advanced";

export interface HealthResponse {
  status: string;
  version: string;
  tree_sitter_languages: string[];
  ai_enabled: boolean;
}

export interface AnalyzeRequest {
  source_type: "local" | "github";
  source: string;
  branch?: string | null;
  force_refresh?: boolean;
}

export interface JobStatus {
  job_id: string;
  status: "queued" | "running" | "completed" | "failed";
  progress: number;
  stage: string;
  repo_id?: string | null;
  error?: string | null;
}

export interface SymbolInfo {
  id: string;
  name: string;
  kind:
    | "function"
    | "async_function"
    | "class"
    | "method"
    | "component"
    | "interface"
    | "type"
    | "struct"
    | "constant";
  file_path: string;
  start_line: number;
  end_line: number;
  complexity: number;
  has_docstring: boolean;
  exported: boolean;
  parent?: string | null;
  calls: string[];
  analysis_type: AnalysisType;
}

export interface ImportEdge {
  source_file: string;
  target_file?: string | null;
  raw_specifier: string;
  imported_names: string[];
  line: number;
  resolution: "internal_verified" | "internal_heuristic" | "external" | "unresolved";
  analysis_type: AnalysisType;
  confidence: number;
}

export interface TodoItem {
  file_path: string;
  line: number;
  tag: string;
  text: string;
}

export interface FileRecord {
  path: string;
  name: string;
  directory: string;
  language: string;
  tier: "tier1_ast" | "tier2_structural" | "metadata" | "other";
  parser_engine: string;
  size_bytes: number;
  loc: number;
  blank_lines: number;
  comment_lines: number;
  complexity: number;
  max_symbol_complexity: number;
  symbol_count: number;
  documented_symbols: number;
  fan_in: number;
  fan_out: number;
  centrality: number;
  layer: string;
  cluster: string;
  is_entry_point: boolean;
  is_test: boolean;
  is_config: boolean;
  is_doc: boolean;
  symbols: SymbolInfo[];
  imports: ImportEdge[];
  todos: TodoItem[];
}

export interface FrameworkDetection {
  name: string;
  category: string;
  evidence: string[];
  analysis_type: AnalysisType;
}

export interface LanguageStat {
  language: string;
  files: number;
  loc: number;
  percentage: number;
  tier: string;
}

export interface DocHealth {
  has_readme: boolean;
  readme_path?: string | null;
  has_contributing: boolean;
  contributing_path?: string | null;
  has_license: boolean;
  license_path?: string | null;
  has_changelog: boolean;
  doc_files: string[];
  symbol_doc_coverage: number;
  score: number;
}

export interface ExternalDependency {
  name: string;
  ecosystem: string;
  version_spec?: string | null;
  manifest_path: string;
  usage_count: number;
}

export interface RepoSummary {
  repo_id: string;
  name: string;
  source_type: "local" | "github";
  source: string;
  branch?: string | null;
  commit_sha?: string | null;
  analyzed_at: string;
  analysis_time_ms: number;
  total_files: number;
  analyzed_code_files: number;
  skipped_files: number;
  total_loc: number;
  total_symbols: number;
  total_internal_edges: number;
  total_external_deps: number;
  circular_dependencies: string[][];
  languages: LanguageStat[];
  frameworks: FrameworkDetection[];
  doc_health: DocHealth;
  external_dependencies: ExternalDependency[];
  warnings: string[];
  is_git_repo: boolean;
  github_url?: string | null;
}

export interface TreeNode {
  name: string;
  path: string;
  type: "dir" | "file";
  language?: string | null;
  loc: number;
  complexity: number;
  layer?: string | null;
  is_entry_point: boolean;
  children: TreeNode[];
}

export interface GraphNode {
  id: string;
  label: string;
  node_type: "file" | "cluster";
  path: string;
  language: string;
  layer: string;
  cluster: string;
  loc: number;
  complexity: number;
  symbol_count: number;
  fan_in: number;
  fan_out: number;
  is_entry_point: boolean;
  is_test: boolean;
  file_count: number;
  x: number;
  y: number;
  analysis_type: AnalysisType;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  label: string;
  weight: number;
  resolution: "internal_verified" | "internal_heuristic" | "cluster_aggregate";
  analysis_type: AnalysisType;
  confidence: number;
  is_cycle: boolean;
}

export interface GraphResponse {
  repo_id: string;
  mode: "files" | "clusters";
  total_nodes: number;
  returned_nodes: number;
  truncated: boolean;
  clusters: string[];
  layers: string[];
  nodes: GraphNode[];
  edges: GraphEdge[];
  cycles: string[][];
}

export interface FileDetailResponse {
  file: FileRecord;
  content: string;
  truncated: boolean;
  stale?: boolean;
  stale_reason?: string | null;
  dependents: string[];
  dependencies: string[];
}

export interface SearchMatch {
  kind: "file" | "symbol" | "code";
  file_path: string;
  line?: number | null;
  name: string;
  snippet: string;
  language: string;
  symbol_kind?: string | null;
}

export interface SearchResponse {
  query: string;
  total: number;
  matches: SearchMatch[];
}

export interface GPSEvidence {
  file_path: string;
  line?: number | null;
  snippet: string;
  reason: string;
}

export interface GPSLandmark {
  category:
    | "entry_points"
    | "connectors"
    | "business_logic"
    | "interface"
    | "tests"
    | "configuration";
  title: string;
  description: string;
  files: string[];
  evidence: GPSEvidence[];
  analysis_type: AnalysisType;
}

export interface GPSCheckpoint {
  id: string;
  step: number;
  title: string;
  category: string;
  file_path: string;
  start_line: number;
  end_line: number;
  focus_symbols: string[];
  summary: string;
  why_read: string;
  evidence: GPSEvidence[];
  next_files: string[];
  analysis_type: AnalysisType;
  completed: boolean;
}

export interface GPSResponse {
  repo_id: string;
  completed_count: number;
  total_checkpoints: number;
  landmarks: GPSLandmark[];
  route: GPSCheckpoint[];
}

export interface RadarOpportunity {
  id: string;
  category:
    | "good_first_issue"
    | "missing_docs"
    | "untested_module"
    | "high_complexity"
    | "todo_comment";
  title: string;
  description: string;
  difficulty: DifficultyLevel;
  impact: "low" | "medium" | "high";
  file_path?: string | null;
  line?: number | null;
  symbol_name?: string | null;
  url?: string | null;
  evidence: string;
  analysis_type: AnalysisType;
  note: string;
}

export interface ProjectConvention {
  name: string;
  detail: string;
  evidence_path: string;
}

export interface RadarResponse {
  repo_id: string;
  total_opportunities: number;
  by_difficulty: Record<string, number>;
  by_category: Record<string, number>;
  conventions: ProjectConvention[];
  contributing_guide_path?: string | null;
  opportunities: RadarOpportunity[];
}

export interface HeatmapFile {
  path: string;
  language: string;
  layer: string;
  cluster: string;
  loc: number;
  complexity: number;
  max_symbol_complexity: number;
  fan_in: number;
  fan_out: number;
  hotspot_score: number;
  risk_level: "low" | "moderate" | "high" | "critical";
}

export interface HeatmapFunction {
  id: string;
  name: string;
  kind: string;
  file_path: string;
  start_line: number;
  end_line: number;
  complexity: number;
  loc: number;
  has_docstring: boolean;
}

export interface HeatmapResponse {
  repo_id: string;
  files: HeatmapFile[];
  top_functions: HeatmapFunction[];
  max_complexity: number;
  avg_complexity: number;
}

export interface ImpactedItem {
  file_path: string;
  layer: string;
  language: string;
  depth: number;
  relationship: "direct" | "indirect";
  confidence: number;
  confidence_tier: ConfidenceTier;
  analysis_type: AnalysisType;
  paths: string[][];
  is_test: boolean;
  is_entry_point: boolean;
}

export interface ImpactResponse {
  repo_id: string;
  target_type: "file" | "symbol";
  target_id: string;
  target_file: string;
  target_label: string;
  direct_count: number;
  indirect_count: number;
  total_impacted: number;
  affected_tests: string[];
  touches_entry_point: boolean;
  in_cycle: boolean;
  risk_level: "low" | "moderate" | "high" | "critical";
  impacted: ImpactedItem[];
  subgraph_nodes: GraphNode[];
  subgraph_edges: GraphEdge[];
  notes: string[];
}

export interface CommitInfo {
  sha: string;
  short_sha: string;
  message: string;
  author: string;
  date: string;
}

export interface CompareResponse {
  repo_id: string;
  base_ref: string;
  head_ref: string;
  files_added: string[];
  files_removed: string[];
  files_modified: string[];
  edges_added: Array<{ source: string; target: string }>;
  edges_removed: Array<{ source: string; target: string }>;
  complexity_delta: number;
  loc_delta: number;
  symbol_delta: number;
  summary: string;
  details: Record<string, unknown>;
}

export interface RepoListItem {
  repo_id: string;
  name: string;
  source_type: "local" | "github";
  source: string;
  analyzed_at: string;
  total_files: number;
  total_loc: number;
  primary_language: string;
}
