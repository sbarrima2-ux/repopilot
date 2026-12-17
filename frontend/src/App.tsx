import { useCallback, useEffect, useState } from "react";
import { AlertCircle, Loader2, X } from "lucide-react";
import { api } from "./api/client";
import type { HealthResponse, RepoListItem, RepoSummary, TreeNode } from "./types/repopilot";
import { TopBar } from "./components/TopBar";
import { Sidebar } from "./components/Sidebar";
import { SourceInspector, type InspectorTarget } from "./components/SourceInspector";
import { EmptyLanding } from "./components/EmptyLanding";
import { OverviewView } from "./views/OverviewView";
import { ArchitectureMapView } from "./views/ArchitectureMapView";
import { CodebaseGPSView } from "./views/CodebaseGPSView";
import { ContributionRadarView } from "./views/ContributionRadarView";
import { ChangeImpactView, type ImpactTarget } from "./views/ChangeImpactView";
import { ComplexityHeatmapView } from "./views/ComplexityHeatmapView";
import { CodeSearchView } from "./views/CodeSearchView";
import type { ViewId } from "./utils/format";

const THEME_STORAGE_KEY = "repopilot-theme";

const SHORTCUT_TO_VIEW: Record<string, ViewId> = {
  "1": "overview",
  "2": "architecture",
  "3": "gps",
  "4": "radar",
  "5": "impact",
  "6": "heatmap",
  "7": "search",
};

function readInitialTheme(): "dark" | "light" {
  try {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === "light" || saved === "dark") return saved;
  } catch {
    // Ignore storage unavailability
  }
  return "dark";
}

function isEditableElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable;
}

export default function App() {
  const [theme, setTheme] = useState<"dark" | "light">(readInitialTheme);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [recentRepos, setRecentRepos] = useState<RepoListItem[]>([]);
  const [activeRepo, setActiveRepo] = useState<RepoSummary | null>(null);
  const [tree, setTree] = useState<TreeNode | null>(null);
  const [activeView, setActiveView] = useState<ViewId>("overview");

  const [inspectorTarget, setInspectorTarget] = useState<InspectorTarget | null>(null);
  const [impactTarget, setImpactTarget] = useState<ImpactTarget | null>(null);
  const [searchFocusTrigger, setSearchFocusTrigger] = useState(0);

  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  // Sync theme attribute & localStorage
  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // Ignore storage errors
    }
  }, [theme]);

  const refreshRecentRepos = useCallback(async () => {
    try {
      const list = await api.listRepos();
      setRecentRepos(Array.isArray(list) ? list : []);
    } catch {
      // Non-fatal on initial boot if backend isn't reachable yet
    }
  }, []);

  // Boot: health + recent repos
  useEffect(() => {
    api
      .getHealth()
      .then((h) => setHealth(h))
      .catch(() => {});
    refreshRecentRepos();
  }, [refreshRecentRepos]);

  // Global keyboard shortcuts
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setInspectorTarget(null);
        return;
      }

      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        if (activeRepo) {
          e.preventDefault();
          setActiveView("search");
          setSearchFocusTrigger((n) => n + 1);
        }
        return;
      }

      if (isEditableElement(e.target) || e.metaKey || e.ctrlKey || e.altKey) {
        return;
      }

      if (!activeRepo) return;

      if (e.key === "/") {
        e.preventDefault();
        setActiveView("search");
        setSearchFocusTrigger((n) => n + 1);
        return;
      }

      const mapped = SHORTCUT_TO_VIEW[e.key];
      if (mapped) {
        e.preventDefault();
        setActiveView(mapped);
        if (mapped === "search") {
          setSearchFocusTrigger((n) => n + 1);
        }
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [activeRepo]);

  const loadRepoContext = useCallback(async (repoSummary: RepoSummary) => {
    setActiveRepo(repoSummary);
    setActiveView("overview");
    setInspectorTarget(null);
    setImpactTarget(null);
    setTree(null);
    try {
      const treeRes = await api.getTree(repoSummary.repo_id);
      setTree(treeRes);
    } catch {
      // Tree is supplementary; don't block main view
    }
  }, []);

  const handleAnalyze = async (
    sourceType: "local" | "github",
    source: string,
    forceRefresh = false
  ) => {
    setIsAnalyzing(true);
    setErrorBanner(null);
    setStatusMessage(`${forceRefresh ? "Refreshing" : "Analyzing"} ${source}…`);
    try {
      const summary = await api.analyzeRepo({
        source_type: sourceType,
        source,
        force_refresh: forceRefresh,
      });
      await loadRepoContext(summary);
      await refreshRecentRepos();
    } catch (err: unknown) {
      setErrorBanner(err instanceof Error ? err.message : "Failed to analyze repository");
    } finally {
      setIsAnalyzing(false);
      setStatusMessage(null);
    }
  };

  const handleRefreshRepo = () => {
    if (!activeRepo || isAnalyzing) return;
    handleAnalyze(activeRepo.source_type, activeRepo.source, true);
  };

  const handleSelectRepo = async (repoId: string) => {
    setIsAnalyzing(true);
    setErrorBanner(null);
    setStatusMessage("Loading analyzed repository…");
    try {
      const summary = await api.getRepo(repoId);
      await loadRepoContext(summary);
    } catch (err: unknown) {
      setErrorBanner(err instanceof Error ? err.message : "Failed to load repository");
    } finally {
      setIsAnalyzing(false);
      setStatusMessage(null);
    }
  };

  const handleDeleteRepo = async (repoId: string) => {
    setErrorBanner(null);
    try {
      await api.deleteRepo(repoId);
      setRecentRepos((prev) => prev.filter((r) => r.repo_id !== repoId));
      if (activeRepo?.repo_id === repoId) {
        setActiveRepo(null);
        setTree(null);
        setInspectorTarget(null);
      }
    } catch (err: unknown) {
      setErrorBanner(err instanceof Error ? err.message : "Failed to delete repository");
    }
  };

  const handleOpenFile = useCallback((path: string, startLine?: number, endLine?: number) => {
    setInspectorTarget({ path, startLine, endLine });
  }, []);

  const handleInspectImpact = useCallback((targetType: "file" | "symbol", targetId: string) => {
    setImpactTarget({ target_type: targetType, target_id: targetId });
    setInspectorTarget(null);
    setActiveView("impact");
  }, []);

  const handleFocusSearch = () => {
    if (!activeRepo) return;
    setActiveView("search");
    setSearchFocusTrigger((n) => n + 1);
  };

  return (
    <div className="app-shell">
      <TopBar
        theme={theme}
        onToggleTheme={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
        activeRepo={activeRepo}
        recentRepos={recentRepos}
        isAnalyzing={isAnalyzing}
        onAnalyze={handleAnalyze}
        onRefreshRepo={handleRefreshRepo}
        onSelectRepo={handleSelectRepo}
        onDeleteRepo={handleDeleteRepo}
        onGoHome={() => {
          setActiveRepo(null);
          setTree(null);
          setInspectorTarget(null);
        }}
        onFocusSearch={handleFocusSearch}
        version={health?.version}
      />

      {statusMessage && (
        <div className="banner banner-info" role="status">
          <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
            <Loader2 size={14} className="spin" />
            {statusMessage}
          </span>
        </div>
      )}

      {errorBanner && (
        <div className="banner banner-error" role="alert">
          <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
            <AlertCircle size={15} />
            {errorBanner}
          </span>
          <button
            type="button"
            className="btn btn-ghost btn-icon"
            style={{ width: 24, height: 24, color: "inherit" }}
            onClick={() => setErrorBanner(null)}
            aria-label="Dismiss error"
          >
            <X size={14} />
          </button>
        </div>
      )}

      <div className="workspace-body">
        {!activeRepo ? (
          <EmptyLanding
            recentRepos={recentRepos}
            isAnalyzing={isAnalyzing}
            onAnalyze={handleAnalyze}
            onSelectRepo={handleSelectRepo}
            onDeleteRepo={handleDeleteRepo}
          />
        ) : (
          <>
            <Sidebar
              activeView={activeView}
              onSelectView={(v) => {
                setActiveView(v);
                if (v === "search") setSearchFocusTrigger((n) => n + 1);
              }}
              tree={tree}
              selectedFilePath={inspectorTarget?.path ?? null}
              onSelectFile={(path) => handleOpenFile(path)}
            />

            <main className="main-content">
              {activeView === "overview" && (
                <OverviewView
                  repo={activeRepo}
                  onNavigate={(v) => setActiveView(v)}
                  onOpenFile={(path) => handleOpenFile(path)}
                />
              )}

              {activeView === "architecture" && (
                <ArchitectureMapView
                  repoId={activeRepo.repo_id}
                  onOpenFile={(path) => handleOpenFile(path)}
                  onInspectImpact={handleInspectImpact}
                />
              )}

              {activeView === "gps" && (
                <CodebaseGPSView
                  repoId={activeRepo.repo_id}
                  onOpenFile={handleOpenFile}
                  onInspectImpact={handleInspectImpact}
                />
              )}

              {activeView === "radar" && (
                <ContributionRadarView
                  repoId={activeRepo.repo_id}
                  onOpenFile={handleOpenFile}
                />
              )}

              {activeView === "impact" && (
                <ChangeImpactView
                  repoId={activeRepo.repo_id}
                  isGitRepo={activeRepo.is_git_repo}
                  tree={tree}
                  initialTarget={impactTarget}
                  onOpenFile={(path) => handleOpenFile(path)}
                />
              )}

              {activeView === "heatmap" && (
                <ComplexityHeatmapView
                  repoId={activeRepo.repo_id}
                  onOpenFile={handleOpenFile}
                />
              )}

              {activeView === "search" && (
                <CodeSearchView
                  repoId={activeRepo.repo_id}
                  focusTrigger={searchFocusTrigger}
                  onOpenFile={handleOpenFile}
                />
              )}
            </main>

            <SourceInspector
              repoId={activeRepo.repo_id}
              target={inspectorTarget}
              onClose={() => setInspectorTarget(null)}
              onOpenFile={handleOpenFile}
              onInspectImpact={handleInspectImpact}
            />
          </>
        )}
      </div>
    </div>
  );
}
