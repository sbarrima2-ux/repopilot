import type {
  AnalyzeRequest,
  CommitInfo,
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
} from "../types/repopilot";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function extractErrorDetail(res: Response): Promise<string> {
  try {
    const text = await res.text();
    if (!text) return `Request failed with status ${res.status}`;
    try {
      const parsed = JSON.parse(text) as { detail?: unknown; message?: string };
      if (typeof parsed.detail === "string") return parsed.detail;
      if (Array.isArray(parsed.detail)) {
        return parsed.detail
          .map((item) => {
            if (typeof item === "string") return item;
            if (item && typeof item === "object" && "msg" in item) {
              const loc =
                "loc" in item && Array.isArray((item as { loc?: unknown[] }).loc)
                  ? `${(item as { loc: unknown[] }).loc.join(".")}: `
                  : "";
              return `${loc}${String((item as { msg: unknown }).msg)}`;
            }
            return JSON.stringify(item);
          })
          .join("; ");
      }
      if (parsed.detail && typeof parsed.detail === "object") {
        return JSON.stringify(parsed.detail);
      }
      if (typeof parsed.message === "string") return parsed.message;
    } catch {
      return text.slice(0, 300);
    }
    return `Request failed with status ${res.status}`;
  } catch {
    return `Request failed with status ${res.status}`;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: {
      Accept: "application/json",
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers ?? {}),
    },
  });

  if (!res.ok) {
    const detail = await extractErrorDetail(res);
    throw new ApiError(res.status, detail);
  }

  if (res.status === 204) {
    return undefined as T;
  }

  return (await res.json()) as T;
}

function buildQuery(params: Record<string, string | number | boolean | undefined | null>): string {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      qs.set(key, String(value));
    }
  }
  const encoded = qs.toString();
  return encoded ? `?${encoded}` : "";
}

export interface GraphQueryParams {
  mode?: "files" | "clusters";
  cluster?: string;
  language?: string;
  layer?: string;
  search?: string;
  hide_tests?: boolean;
  limit?: number;
}

export interface ImpactQueryParams {
  target_type: "file" | "symbol";
  target_id: string;
  max_depth?: number;
}

export const api = {
  getHealth(): Promise<HealthResponse> {
    return request<HealthResponse>("/api/health");
  },

  listRepos(): Promise<RepoListItem[]> {
    return request<RepoListItem[]>("/api/repos");
  },

  analyzeRepo(body: AnalyzeRequest): Promise<RepoSummary> {
    return request<RepoSummary>("/api/repos/analyze", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  analyzeRepoAsync(body: AnalyzeRequest): Promise<JobStatus> {
    return request<JobStatus>("/api/repos/analyze/async", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  getJob(jobId: string): Promise<JobStatus> {
    return request<JobStatus>(`/api/jobs/${encodeURIComponent(jobId)}`);
  },

  getRepo(repoId: string): Promise<RepoSummary> {
    return request<RepoSummary>(`/api/repos/${encodeURIComponent(repoId)}`);
  },

  deleteRepo(repoId: string): Promise<{ deleted: boolean } | void> {
    return request<{ deleted: boolean } | void>(`/api/repos/${encodeURIComponent(repoId)}`, {
      method: "DELETE",
    });
  },

  getTree(repoId: string): Promise<TreeNode> {
    return request<TreeNode>(`/api/repos/${encodeURIComponent(repoId)}/tree`);
  },

  getGraph(repoId: string, params: GraphQueryParams = {}): Promise<GraphResponse> {
    const qs = buildQuery({
      mode: params.mode,
      cluster: params.cluster,
      language: params.language,
      layer: params.layer,
      search: params.search,
      hide_tests: params.hide_tests,
      limit: params.limit,
    });
    return request<GraphResponse>(`/api/repos/${encodeURIComponent(repoId)}/graph${qs}`);
  },

  getFile(repoId: string, path: string): Promise<FileDetailResponse> {
    const qs = buildQuery({ path });
    return request<FileDetailResponse>(`/api/repos/${encodeURIComponent(repoId)}/file${qs}`);
  },

  searchRepo(
    repoId: string,
    q: string,
    kind: "all" | "file" | "symbol" | "code" = "all"
  ): Promise<SearchResponse> {
    const qs = buildQuery({ q, kind });
    return request<SearchResponse>(`/api/repos/${encodeURIComponent(repoId)}/search${qs}`);
  },

  getGPS(repoId: string): Promise<GPSResponse> {
    return request<GPSResponse>(`/api/repos/${encodeURIComponent(repoId)}/gps`);
  },

  updateGPSCheckpoint(
    repoId: string,
    checkpointId: string,
    completed: boolean
  ): Promise<GPSResponse | { checkpoint_id: string; completed: boolean }> {
    return request<GPSResponse | { checkpoint_id: string; completed: boolean }>(
      `/api/repos/${encodeURIComponent(repoId)}/gps/checkpoints/${encodeURIComponent(checkpointId)}`,
      {
        method: "PUT",
        body: JSON.stringify({ completed }),
      }
    );
  },

  getRadar(repoId: string): Promise<RadarResponse> {
    return request<RadarResponse>(`/api/repos/${encodeURIComponent(repoId)}/radar`);
  },

  getHeatmap(repoId: string): Promise<HeatmapResponse> {
    return request<HeatmapResponse>(`/api/repos/${encodeURIComponent(repoId)}/heatmap`);
  },

  getImpact(repoId: string, params: ImpactQueryParams): Promise<ImpactResponse> {
    const qs = buildQuery({
      target_type: params.target_type,
      target_id: params.target_id,
      max_depth: params.max_depth ?? 4,
    });
    return request<ImpactResponse>(`/api/repos/${encodeURIComponent(repoId)}/impact${qs}`);
  },

  getCommits(repoId: string, limit = 30): Promise<CommitInfo[]> {
    const qs = buildQuery({ limit });
    return request<CommitInfo[]>(`/api/repos/${encodeURIComponent(repoId)}/commits${qs}`);
  },

  compareCommits(repoId: string, base_ref: string, head_ref: string): Promise<CompareResponse> {
    return request<CompareResponse>(`/api/repos/${encodeURIComponent(repoId)}/compare`, {
      method: "POST",
      body: JSON.stringify({ base_ref, head_ref }),
    });
  },

  exportReportUrl(repoId: string, format: "markdown" | "json" | "mermaid"): string {
    return `/api/repos/${encodeURIComponent(repoId)}/export?format=${encodeURIComponent(format)}`;
  },
};
