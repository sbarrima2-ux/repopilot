import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import App from "../App";
import type {
  GPSResponse,
  ImpactResponse,
  RadarResponse,
  RepoListItem,
  RepoSummary,
  TreeNode,
} from "../types/repopilot";

const mockRepoList: RepoListItem[] = [
  {
    repo_id: "repo-1",
    name: "acme-engine",
    source_type: "local",
    source: "/tmp/acme-engine",
    analyzed_at: "2026-12-16T01:00:00Z",
    total_files: 18,
    total_loc: 2410,
    primary_language: "Python",
  },
];

const mockSummary: RepoSummary = {
  repo_id: "repo-1",
  name: "acme-engine",
  source_type: "local",
  source: "/tmp/acme-engine",
  branch: "main",
  commit_sha: "abcdef1234567890",
  analyzed_at: "2026-12-16T01:00:00Z",
  analysis_time_ms: 142,
  total_files: 18,
  analyzed_code_files: 14,
  skipped_files: 2,
  total_loc: 2410,
  total_symbols: 95,
  total_internal_edges: 27,
  total_external_deps: 5,
  circular_dependencies: [["src/a.py", "src/b.py"]],
  languages: [
    { language: "Python", files: 12, loc: 2100, percentage: 87.1, tier: "tier1_ast" },
    { language: "TypeScript", files: 2, loc: 310, percentage: 12.9, tier: "tier1_ast" },
  ],
  frameworks: [
    {
      name: "FastAPI",
      category: "web",
      evidence: ["src/api/app.py:3"],
      analysis_type: "verified_static",
    },
  ],
  doc_health: {
    has_readme: true,
    readme_path: "README.md",
    has_contributing: true,
    contributing_path: "CONTRIBUTING.md",
    has_license: true,
    license_path: "LICENSE",
    has_changelog: false,
    doc_files: ["README.md", "CONTRIBUTING.md"],
    symbol_doc_coverage: 72.0,
    score: 82,
  },
  external_dependencies: [
    {
      name: "fastapi",
      ecosystem: "pypi",
      version_spec: ">=0.115",
      manifest_path: "pyproject.toml",
      usage_count: 4,
    },
  ],
  warnings: [],
  is_git_repo: true,
  github_url: null,
};

const mockTree: TreeNode = {
  name: "acme-engine",
  path: "",
  type: "dir",
  loc: 2410,
  complexity: 42,
  is_entry_point: false,
  children: [
    {
      name: "src",
      path: "src",
      type: "dir",
      loc: 2100,
      complexity: 38,
      is_entry_point: false,
      children: [
        {
          name: "main.py",
          path: "src/main.py",
          type: "file",
          language: "Python",
          loc: 120,
          complexity: 6,
          layer: "entry",
          is_entry_point: true,
          children: [],
        },
        {
          name: "service.py",
          path: "src/service.py",
          type: "file",
          language: "Python",
          loc: 340,
          complexity: 14,
          layer: "core",
          is_entry_point: false,
          children: [],
        },
      ],
    },
  ],
};

const mockGPS: GPSResponse = {
  repo_id: "repo-1",
  completed_count: 0,
  total_checkpoints: 2,
  landmarks: [
    {
      category: "entry_points",
      title: "Entry Points",
      description: "Primary startup modules where execution begins.",
      files: ["src/main.py"],
      evidence: [
        {
          file_path: "src/main.py",
          line: 12,
          snippet: "if __name__ == '__main__': run()",
          reason: "CLI main guard detected",
        },
      ],
      analysis_type: "verified_static",
    },
  ],
  route: [
    {
      id: "cp-1",
      step: 1,
      title: "Start at Application Entry",
      category: "entry_points",
      file_path: "src/main.py",
      start_line: 1,
      end_line: 40,
      focus_symbols: ["create_app"],
      summary: "Bootstraps router and dependency graph.",
      why_read: "Shows how requests enter the system.",
      evidence: [
        {
          file_path: "src/main.py",
          line: 10,
          snippet: "app = FastAPI()",
          reason: "FastAPI application initialization",
        },
      ],
      next_files: ["src/service.py"],
      analysis_type: "verified_static",
      completed: false,
    },
    {
      id: "cp-2",
      step: 2,
      title: "Inspect Core Domain Service",
      category: "business_logic",
      file_path: "src/service.py",
      start_line: 1,
      end_line: 90,
      focus_symbols: ["compute_graph"],
      summary: "Core business orchestration logic.",
      why_read: "Highest centrality module in repository.",
      evidence: [],
      next_files: [],
      analysis_type: "heuristic",
      completed: false,
    },
  ],
};

const mockRadar: RadarResponse = {
  repo_id: "repo-1",
  total_opportunities: 2,
  by_difficulty: { starter: 1, intermediate: 0, advanced: 1 },
  by_category: {
    good_first_issue: 0,
    missing_docs: 1,
    untested_module: 0,
    high_complexity: 1,
    todo_comment: 0,
  },
  conventions: [
    { name: "pytest", detail: "Python test suite", evidence_path: "pyproject.toml" },
  ],
  contributing_guide_path: "CONTRIBUTING.md",
  opportunities: [
    {
      id: "rad-1",
      category: "missing_docs",
      title: "Document exported helper parse_config",
      description: "Public function has no docstring.",
      difficulty: "starter",
      impact: "low",
      file_path: "src/main.py",
      line: 22,
      symbol_name: "parse_config",
      url: null,
      evidence: "def parse_config(path: str) -> dict:",
      analysis_type: "heuristic",
      note: "Heuristic gap — verify whether maintainers require docstrings on internal helpers.",
    },
    {
      id: "rad-2",
      category: "high_complexity",
      title: "Refactor compute_graph branching",
      description: "Cyclomatic complexity is 18.",
      difficulty: "advanced",
      impact: "high",
      file_path: "src/service.py",
      line: 45,
      symbol_name: "compute_graph",
      url: null,
      evidence: "CC=18 across 85 lines",
      analysis_type: "verified_static",
      note: "Static complexity threshold exceeded; inspect tests before refactoring.",
    },
  ],
};

const mockImpact: ImpactResponse = {
  repo_id: "repo-1",
  target_type: "file",
  target_id: "src/main.py",
  target_file: "src/main.py",
  target_label: "src/main.py",
  direct_count: 1,
  indirect_count: 1,
  total_impacted: 2,
  affected_tests: ["tests/test_main.py"],
  touches_entry_point: true,
  in_cycle: false,
  risk_level: "high",
  impacted: [
    {
      file_path: "src/service.py",
      layer: "core",
      language: "Python",
      depth: 1,
      relationship: "direct",
      confidence: 0.95,
      confidence_tier: "high",
      analysis_type: "verified_static",
      paths: [["src/main.py", "src/service.py"]],
      is_test: false,
      is_entry_point: false,
    },
    {
      file_path: "tests/test_main.py",
      layer: "test",
      language: "Python",
      depth: 2,
      relationship: "indirect",
      confidence: 0.72,
      confidence_tier: "medium",
      analysis_type: "heuristic",
      paths: [["src/main.py", "src/service.py", "tests/test_main.py"]],
      is_test: true,
      is_entry_point: false,
    },
  ],
  subgraph_nodes: [
    {
      id: "src/main.py",
      label: "main.py",
      node_type: "file",
      path: "src/main.py",
      language: "Python",
      layer: "entry",
      cluster: "src",
      loc: 120,
      complexity: 6,
      symbol_count: 4,
      fan_in: 1,
      fan_out: 2,
      is_entry_point: true,
      is_test: false,
      file_count: 1,
      x: 0,
      y: 0,
      analysis_type: "verified_static",
    },
    {
      id: "src/service.py",
      label: "service.py",
      node_type: "file",
      path: "src/service.py",
      language: "Python",
      layer: "core",
      cluster: "src",
      loc: 340,
      complexity: 14,
      symbol_count: 9,
      fan_in: 1,
      fan_out: 0,
      is_entry_point: false,
      is_test: false,
      file_count: 1,
      x: 280,
      y: 0,
      analysis_type: "verified_static",
    },
  ],
  subgraph_edges: [
    {
      id: "e1",
      source: "src/main.py",
      target: "src/service.py",
      label: "",
      weight: 1,
      resolution: "internal_verified",
      analysis_type: "verified_static",
      confidence: 0.95,
      is_cycle: false,
    },
  ],
  notes: ["Direct edges verified via Python AST imports; depth-2 edges apply confidence decay."],
};

function makeJsonResponse(data: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => data,
    text: async () => JSON.stringify(data),
  } as Response;
}

describe("RepoPilot Frontend", () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    window.localStorage.clear();
    document.documentElement.setAttribute("data-theme", "dark");

    fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";

      if (url === "/api/health") {
        return makeJsonResponse({
          status: "ok",
          version: "0.1.0",
          tree_sitter_languages: ["python", "typescript"],
          ai_enabled: false,
        });
      }
      if (url === "/api/repos" && method === "GET") {
        return makeJsonResponse(mockRepoList);
      }
      if (url === "/api/repos/repo-1" && method === "GET") {
        return makeJsonResponse(mockSummary);
      }
      if (url === "/api/repos/repo-1/tree") {
        return makeJsonResponse(mockTree);
      }
      if (url === "/api/repos/repo-1/gps" && method === "GET") {
        return makeJsonResponse(mockGPS);
      }
      if (url === "/api/repos/repo-1/gps/checkpoints/cp-1" && method === "PUT") {
        return makeJsonResponse({
          ...mockGPS,
          completed_count: 1,
          route: mockGPS.route.map((c) => (c.id === "cp-1" ? { ...c, completed: true } : c)),
        });
      }
      if (url === "/api/repos/repo-1/radar") {
        return makeJsonResponse(mockRadar);
      }
      if (url.startsWith("/api/repos/repo-1/impact")) {
        return makeJsonResponse(mockImpact);
      }
      if (url === "/api/repos/analyze" && method === "POST") {
        return makeJsonResponse({ detail: "Path escapes allowed root directory" }, 400);
      }
      return makeJsonResponse({ detail: `Unhandled mock route: ${url}` }, 404);
    });

    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("renders empty landing state with recent repositories and toggles dark/light theme", async () => {
    render(<App />);

    expect(await screen.findByText("Recent Analyzed Repositories")).toBeInTheDocument();
    expect(screen.getByText("acme-engine")).toBeInTheDocument();
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");

    const themeButton = screen.getByRole("button", { name: /switch to light mode/i });
    fireEvent.click(themeButton);

    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(window.localStorage.getItem("repopilot-theme")).toBe("light");

    const darkButton = screen.getByRole("button", { name: /switch to dark mode/i });
    fireEvent.click(darkButton);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
  });

  it("loads a repository, switches views, persists GPS checkpoints, filters Radar, and displays Change Impact", async () => {
    render(<App />);

    // Open recent repo from landing
    const openBtn = await screen.findByRole("button", { name: /^open$/i });
    fireEvent.click(openBtn);

    // Overview view renders KPIs & frameworks
    expect(await screen.findByText("Language Distribution")).toBeInTheDocument();
    expect(screen.getByText("FastAPI")).toBeInTheDocument();
    expect(screen.getByText("82/100")).toBeInTheDocument();

    const sidebar = within(screen.getByLabelText("Workspace navigation"));

    // Switch to Codebase GPS
    fireEvent.click(sidebar.getByRole("button", { name: /codebase gps/i }));
    expect(await screen.findByText("0 of 2 checkpoints completed (0%)")).toBeInTheDocument();
    expect(screen.getByText("Start at Application Entry")).toBeInTheDocument();

    // Toggle checkpoint #1
    const toggleBtn = screen.getByRole("button", {
      name: /mark checkpoint start at application entry complete/i,
    });
    fireEvent.click(toggleBtn);

    await waitFor(() => {
      expect(screen.getByText("1 of 2 checkpoints completed (50%)")).toBeInTheDocument();
    });
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/repos/repo-1/gps/checkpoints/cp-1",
      expect.objectContaining({ method: "PUT" })
    );

    // Switch to Contribution Radar & filter by difficulty
    fireEvent.click(sidebar.getByRole("button", { name: /contribution radar/i }));
    expect(await screen.findByText("Document exported helper parse_config")).toBeInTheDocument();
    expect(screen.getByText("Refactor compute_graph branching")).toBeInTheDocument();

    const difficultySelect = screen.getByLabelText("Filter by difficulty");
    fireEvent.change(difficultySelect, { target: { value: "starter" } });

    expect(screen.getByText("Document exported helper parse_config")).toBeInTheDocument();
    expect(screen.queryByText("Refactor compute_graph branching")).not.toBeInTheDocument();

    // Switch to Change Impact & verify blast radius metrics + expandable path
    fireEvent.click(sidebar.getByRole("button", { name: /change impact/i }));
    expect(await screen.findByText("Impacted Files & Dependency Paths (2)")).toBeInTheDocument();
    expect(screen.getByText(/Blast radius reaches an application Entry Point/i)).toBeInTheDocument();

    // Expand dependency path row for tests/test_main.py
    fireEvent.click(screen.getByText("tests/test_main.py"));
    expect(await screen.findByText("Dependency Propagation Paths (1)")).toBeInTheDocument();
  });

  it("displays clean FastAPI error detail banner when repository analysis fails", async () => {
    render(<App />);

    const landingInput = await screen.findByLabelText("Repository URL or local path");
    fireEvent.change(landingInput, { target: { value: "https://github.com/bad/repo" } });

    const submitBtn = screen.getByRole("button", { name: /analyze codebase/i });
    fireEvent.click(submitBtn);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Path escapes allowed root directory");

    fireEvent.click(screen.getByRole("button", { name: /dismiss error/i }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
