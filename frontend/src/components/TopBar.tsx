import { useEffect, useRef, useState } from "react";
import {
  ChevronDown,
  Download,
  FolderGit2,
  Github,
  History,
  Loader2,
  Moon,
  RefreshCw,
  Search,
  Sun,
  Trash2,
  Zap,
} from "lucide-react";
import type { RepoListItem, RepoSummary } from "../types/repopilot";
import { api } from "../api/client";
import { Logo } from "./Logo";
import { formatNumber } from "../utils/format";

interface TopBarProps {
  theme: "dark" | "light";
  onToggleTheme: () => void;
  activeRepo: RepoSummary | null;
  recentRepos: RepoListItem[];
  isAnalyzing: boolean;
  onAnalyze: (sourceType: "local" | "github", source: string) => void;
  onRefreshRepo?: () => void;
  onSelectRepo: (repoId: string) => void;
  onDeleteRepo: (repoId: string) => void;
  onGoHome: () => void;
  onFocusSearch: () => void;
  version?: string;
}

export function TopBar({
  theme,
  onToggleTheme,
  activeRepo,
  recentRepos,
  isAnalyzing,
  onAnalyze,
  onRefreshRepo,
  onSelectRepo,
  onDeleteRepo,
  onGoHome,
  onFocusSearch,
  version,
}: TopBarProps) {
  const [sourceType, setSourceType] = useState<"local" | "github">("github");
  const [sourceInput, setSourceInput] = useState("");
  const [recentOpen, setRecentOpen] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);

  const recentRef = useRef<HTMLDivElement>(null);
  const exportRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (recentRef.current && !recentRef.current.contains(e.target as Node)) {
        setRecentOpen(false);
      }
      if (exportRef.current && !exportRef.current.contains(e.target as Node)) {
        setExportOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setRecentOpen(false);
        setExportOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, []);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = sourceInput.trim();
    if (!trimmed || isAnalyzing) return;
    onAnalyze(sourceType, trimmed);
  };

  return (
    <header className="topbar">
      <button
        type="button"
        className="brand-btn"
        onClick={onGoHome}
        title="Return to RepoPilot landing"
      >
        <Logo size={24} />
        <span className="brand-title">RepoPilot</span>
        {version && <span className="brand-version mono">v{version}</span>}
      </button>

      <form className="import-bar" onSubmit={handleSubmit} aria-label="Analyze repository">
        <div className="segmented-toggle" role="group" aria-label="Source type">
          <button
            type="button"
            className={`segmented-btn ${sourceType === "github" ? "active" : ""}`}
            onClick={() => setSourceType("github")}
          >
            <Github size={12} />
            GitHub
          </button>
          <button
            type="button"
            className={`segmented-btn ${sourceType === "local" ? "active" : ""}`}
            onClick={() => setSourceType("local")}
          >
            <FolderGit2 size={12} />
            Local
          </button>
        </div>

        <input
          type="text"
          className="import-input mono"
          value={sourceInput}
          onChange={(e) => setSourceInput(e.target.value)}
          placeholder={
            sourceType === "github"
              ? "https://github.com/owner/repo"
              : "/absolute/path/to/repository"
          }
          aria-label="Repository source"
        />

        {!activeRepo && recentRepos.length > 0 && (
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => onSelectRepo(recentRepos[0].repo_id)}
            title={`Quick load ${recentRepos[0].name}`}
          >
            <Zap size={12} />
            Quick Load
          </button>
        )}

        <button
          type="submit"
          className="btn btn-primary btn-sm"
          disabled={isAnalyzing || !sourceInput.trim()}
        >
          {isAnalyzing ? <Loader2 size={13} className="spin" /> : null}
          {isAnalyzing ? "Analyzing…" : "Analyze"}
        </button>
      </form>

      <div className="topbar-actions">
        {activeRepo && onRefreshRepo && (
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onRefreshRepo}
            disabled={isAnalyzing}
            title="Re-analyze repository (bypass cache)"
            aria-label="Refresh repository analysis"
          >
            <RefreshCw size={13} className={isAnalyzing ? "spin" : undefined} />
            <span>Refresh</span>
          </button>
        )}
        {activeRepo && (
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onFocusSearch}
            title="Search codebase (⌘K or /)"
          >
            <Search size={13} />
            <span>Search</span>
            <span className="kbd">⌘K</span>
          </button>
        )}

        {/* Recent Repositories */}
        <div className="dropdown-wrap" ref={recentRef}>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              setRecentOpen((o) => !o);
              setExportOpen(false);
            }}
            aria-expanded={recentOpen}
          >
            <History size={13} />
            <span>{activeRepo ? activeRepo.name : "Recent"}</span>
            <ChevronDown size={12} />
          </button>

          {recentOpen && (
            <div className="dropdown-menu" role="menu">
              <div className="dropdown-header">Recent Repositories ({recentRepos.length})</div>
              {recentRepos.length === 0 ? (
                <div style={{ padding: "10px 8px", fontSize: 12, color: "var(--text-muted)" }}>
                  No analyzed repositories yet.
                </div>
              ) : (
                recentRepos.map((repo) => (
                  <div
                    key={repo.repo_id}
                    className={`dropdown-item ${activeRepo?.repo_id === repo.repo_id ? "active" : ""}`}
                    style={{ padding: "5px 6px" }}
                  >
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        onSelectRepo(repo.repo_id);
                        setRecentOpen(false);
                      }}
                      style={{
                        border: "none",
                        background: "transparent",
                        textAlign: "left",
                        flex: 1,
                        minWidth: 0,
                        padding: 0,
                      }}
                    >
                      <div
                        style={{
                          fontWeight: 550,
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {repo.name}
                      </div>
                      <div
                        className="mono"
                        style={{ fontSize: 10.5, color: "var(--text-muted)" }}
                      >
                        {repo.primary_language} · {formatNumber(repo.total_files)} files ·{" "}
                        {formatNumber(repo.total_loc)} LOC
                      </div>
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-icon"
                      style={{ width: 24, height: 24 }}
                      title={`Delete ${repo.name} from cache`}
                      aria-label={`Delete ${repo.name} from cache`}
                      onClick={(e) => {
                        e.stopPropagation();
                        onDeleteRepo(repo.repo_id);
                      }}
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                ))
              )}
            </div>
          )}
        </div>

        {/* Export Menu */}
        {activeRepo && (
          <div className="dropdown-wrap" ref={exportRef}>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                setExportOpen((o) => !o);
                setRecentOpen(false);
              }}
              aria-expanded={exportOpen}
            >
              <Download size={13} />
              <span>Export</span>
              <ChevronDown size={12} />
            </button>

            {exportOpen && (
              <div className="dropdown-menu" style={{ minWidth: 190 }} role="menu">
                <div className="dropdown-header">Export Analysis</div>
                <a
                  href={api.exportReportUrl(activeRepo.repo_id, "markdown")}
                  download={`${activeRepo.name}-report.md`}
                  className="dropdown-item"
                  role="menuitem"
                  onClick={() => setExportOpen(false)}
                >
                  <span>Markdown Report</span>
                  <span className="kbd">.md</span>
                </a>
                <a
                  href={api.exportReportUrl(activeRepo.repo_id, "json")}
                  download={`${activeRepo.name}-analysis.json`}
                  className="dropdown-item"
                  role="menuitem"
                  onClick={() => setExportOpen(false)}
                >
                  <span>Full JSON Bundle</span>
                  <span className="kbd">.json</span>
                </a>
                <a
                  href={api.exportReportUrl(activeRepo.repo_id, "mermaid")}
                  download={`${activeRepo.name}-graph.mmd`}
                  className="dropdown-item"
                  role="menuitem"
                  onClick={() => setExportOpen(false)}
                >
                  <span>Mermaid Diagram</span>
                  <span className="kbd">.mmd</span>
                </a>
              </div>
            )}
          </div>
        )}

        {/* Theme Toggle */}
        <button
          type="button"
          className="btn btn-icon"
          onClick={onToggleTheme}
          title={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
          aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
        >
          {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />}
        </button>
      </div>
    </header>
  );
}
