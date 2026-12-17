import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  ExternalLink,
  Eye,
  Info,
  Loader2,
  Radar,
  Search,
  Wrench,
} from "lucide-react";
import { api } from "../api/client";
import type { DifficultyLevel, RadarOpportunity, RadarResponse } from "../types/repopilot";
import { AnalysisTypeBadge, DifficultyBadge } from "../components/Badges";

interface ContributionRadarViewProps {
  repoId: string;
  onOpenFile: (path: string, startLine?: number, endLine?: number) => void;
}

const CATEGORY_LABELS: Record<RadarOpportunity["category"], string> = {
  good_first_issue: "Good First Issues",
  missing_docs: "Missing Docs",
  untested_module: "Untested Modules",
  high_complexity: "High Complexity",
  todo_comment: "TODOs",
};

const ALL_CATEGORIES: Array<RadarOpportunity["category"]> = [
  "good_first_issue",
  "missing_docs",
  "untested_module",
  "high_complexity",
  "todo_comment",
];

export function ContributionRadarView({ repoId, onOpenFile }: ContributionRadarViewProps) {
  const [radar, setRadar] = useState<RadarResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [difficultyFilter, setDifficultyFilter] = useState<DifficultyLevel | "all">("all");
  const [categoryFilter, setCategoryFilter] = useState<RadarOpportunity["category"] | "all">("all");
  const [query, setQuery] = useState("");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    api
      .getRadar(repoId)
      .then((res) => {
        if (!cancelled) {
          setRadar(res);
          setLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load Contribution Radar");
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [repoId]);

  const filteredOpportunities = useMemo(() => {
    if (!radar) return [];
    const q = query.trim().toLowerCase();
    return radar.opportunities.filter((item) => {
      if (difficultyFilter !== "all" && item.difficulty !== difficultyFilter) return false;
      if (categoryFilter !== "all" && item.category !== categoryFilter) return false;
      if (q) {
        const hay = `${item.title} ${item.description} ${item.file_path ?? ""} ${item.evidence}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [radar, difficultyFilter, categoryFilter, query]);

  if (loading) {
    return (
      <div className="empty-state">
        <Loader2 size={22} className="spin" />
        <span>Scanning contribution opportunities &amp; repository conventions…</span>
      </div>
    );
  }

  if (error || !radar) {
    return (
      <div className="empty-state" style={{ color: "var(--rose)" }}>
        <AlertCircle size={22} />
        <span>{error ?? "Unable to load radar data."}</span>
      </div>
    );
  }

  const starterCount = radar.by_difficulty.starter ?? 0;
  const intermediateCount = radar.by_difficulty.intermediate ?? 0;
  const advancedCount = radar.by_difficulty.advanced ?? 0;

  return (
    <div className="view-scroll">
      <div className="view-container">
        {/* Header */}
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 10,
          }}
        >
          <div>
            <h1
              style={{
                margin: 0,
                fontSize: 18,
                fontWeight: 680,
                display: "flex",
                alignItems: "center",
                gap: 8,
              }}
            >
              <Radar size={18} style={{ color: "var(--accent-text)" }} />
              Contribution Radar
            </h1>
            <p className="card-subtitle">
              Ranked entry points for new contributors. Heuristic signals are explicitly marked and
              paired with raw file evidence — verify before opening a PR.
            </p>
          </div>

          {radar.contributing_guide_path && (
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => onOpenFile(radar.contributing_guide_path!)}
            >
              <BookOpen size={13} />
              Read {radar.contributing_guide_path}
            </button>
          )}
        </div>

        {/* Difficulty Summary KPIs */}
        <div className="kpi-grid">
          <button
            type="button"
            className="kpi-card"
            style={{
              textAlign: "left",
              borderColor: difficultyFilter === "all" ? "var(--accent)" : undefined,
            }}
            onClick={() => setDifficultyFilter("all")}
          >
            <div className="kpi-label">Total Opportunities</div>
            <div className="kpi-value mono">{radar.total_opportunities}</div>
            <div className="kpi-sub">All categories &amp; tiers</div>
          </button>

          <button
            type="button"
            className="kpi-card"
            style={{
              textAlign: "left",
              borderColor: difficultyFilter === "starter" ? "var(--emerald)" : undefined,
            }}
            onClick={() =>
              setDifficultyFilter((cur) => (cur === "starter" ? "all" : "starter"))
            }
          >
            <div className="kpi-label" style={{ color: "var(--emerald)" }}>
              Starter
            </div>
            <div className="kpi-value mono">{starterCount}</div>
            <div className="kpi-sub">Docs, TODOs &amp; good first issues</div>
          </button>

          <button
            type="button"
            className="kpi-card"
            style={{
              textAlign: "left",
              borderColor: difficultyFilter === "intermediate" ? "var(--amber)" : undefined,
            }}
            onClick={() =>
              setDifficultyFilter((cur) => (cur === "intermediate" ? "all" : "intermediate"))
            }
          >
            <div className="kpi-label" style={{ color: "var(--amber)" }}>
              Intermediate
            </div>
            <div className="kpi-value mono">{intermediateCount}</div>
            <div className="kpi-sub">Test coverage &amp; scoped modules</div>
          </button>

          <button
            type="button"
            className="kpi-card"
            style={{
              textAlign: "left",
              borderColor: difficultyFilter === "advanced" ? "var(--rose)" : undefined,
            }}
            onClick={() =>
              setDifficultyFilter((cur) => (cur === "advanced" ? "all" : "advanced"))
            }
          >
            <div className="kpi-label" style={{ color: "var(--rose)" }}>
              Advanced
            </div>
            <div className="kpi-value mono">{advancedCount}</div>
            <div className="kpi-sub">High-complexity refactoring</div>
          </button>
        </div>

        {/* Project Conventions Panel */}
        {radar.conventions.length > 0 && (
          <div className="card card-compact">
            <div className="card-header" style={{ marginBottom: 8 }}>
              <h2 className="card-title">
                <Wrench size={14} />
                Detected Project Conventions ({radar.conventions.length})
              </h2>
            </div>
            <div className="chip-row">
              {radar.conventions.map((conv, idx) => (
                <button
                  key={`${conv.name}-${idx}`}
                  type="button"
                  className="file-pill"
                  onClick={() => onOpenFile(conv.evidence_path)}
                  title={`${conv.detail} (${conv.evidence_path})`}
                >
                  <span style={{ fontWeight: 600 }}>{conv.name}</span>
                  <span style={{ color: "var(--text-muted)" }}>· {conv.detail}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Filter Bar */}
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 10,
          }}
        >
          <div className="chip-row" role="group" aria-label="Filter by category">
            <button
              type="button"
              className={`chip ${categoryFilter === "all" ? "active" : ""}`}
              onClick={() => setCategoryFilter("all")}
            >
              All ({radar.opportunities.length})
            </button>
            {ALL_CATEGORIES.map((cat) => (
              <button
                key={cat}
                type="button"
                className={`chip ${categoryFilter === cat ? "active" : ""}`}
                onClick={() => setCategoryFilter(cat)}
              >
                {CATEGORY_LABELS[cat]} ({radar.by_category[cat] ?? 0})
              </button>
            ))}
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <select
              className="select"
              value={difficultyFilter}
              onChange={(e) => setDifficultyFilter(e.target.value as DifficultyLevel | "all")}
              aria-label="Filter by difficulty"
            >
              <option value="all">All Difficulties</option>
              <option value="starter">Starter</option>
              <option value="intermediate">Intermediate</option>
              <option value="advanced">Advanced</option>
            </select>

            <div style={{ position: "relative", display: "flex", alignItems: "center" }}>
              <Search
                size={12}
                style={{ position: "absolute", left: 8, color: "var(--text-muted)", pointerEvents: "none" }}
              />
              <input
                type="text"
                className="input"
                style={{ paddingLeft: 26, width: 190 }}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search opportunities…"
                aria-label="Search opportunities"
              />
            </div>
          </div>
        </div>

        {/* Opportunities List */}
        {filteredOpportunities.length === 0 ? (
          <div className="card empty-state">
            <span>No contribution opportunities match your current filters.</span>
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {filteredOpportunities.map((item) => (
              <article key={item.id} className="card" style={{ display: "flex", flexDirection: "column", gap: 9 }}>
                <div
                  style={{
                    display: "flex",
                    flexWrap: "wrap",
                    alignItems: "flex-start",
                    justifyContent: "space-between",
                    gap: 10,
                  }}
                >
                  <div style={{ display: "flex", flexDirection: "column", gap: 5, flex: 1, minWidth: 240 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 7, flexWrap: "wrap" }}>
                      <h3 style={{ margin: 0, fontSize: 14, fontWeight: 620 }}>{item.title}</h3>
                      <DifficultyBadge level={item.difficulty} />
                      <span className="badge badge-layer">{CATEGORY_LABELS[item.category]}</span>
                      <span className="badge">Impact: {item.impact}</span>
                      <AnalysisTypeBadge type={item.analysis_type} />
                    </div>
                    <p style={{ margin: 0, fontSize: 12.5, color: "var(--text-secondary)" }}>
                      {item.description}
                    </p>
                  </div>

                  <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
                    {item.file_path && (
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() =>
                          onOpenFile(
                            item.file_path!,
                            item.line ?? undefined,
                            item.line ?? undefined
                          )
                        }
                      >
                        <Eye size={12} />
                        Inspect Source
                      </button>
                    )}
                    {item.url && item.url.startsWith("https://github.com/") && (
                      <a
                        href={item.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="btn btn-primary btn-sm"
                      >
                        GitHub Issue
                        <ExternalLink size={11} />
                      </a>
                    )}
                  </div>
                </div>

                {/* Evidence */}
                <div className="evidence-box mono">
                  <div style={{ fontSize: 11, color: "var(--text-muted)", marginBottom: 2 }}>
                    Evidence
                    {item.file_path ? ` · ${item.file_path}${item.line ? `:${item.line}` : ""}` : ""}
                    {item.symbol_name ? ` · ${item.symbol_name}` : ""}
                  </div>
                  <div style={{ color: "var(--text-primary)" }}>{item.evidence}</div>
                </div>

                {/* Honest explanatory note */}
                {item.note && (
                  <div className="note-box">
                    <Info size={13} style={{ flexShrink: 0, marginTop: 2, color: "var(--amber)" }} />
                    <span>{item.note}</span>
                  </div>
                )}
              </article>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
