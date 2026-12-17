import { useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Clock,
  Code2,
  Compass,
  ExternalLink,
  FileCode2,
  GitBranch,
  Layers,
  Network,
  Package,
  Radar,
  RefreshCw,
  XCircle,
} from "lucide-react";
import type { RepoSummary } from "../types/repopilot";
import { AnalysisTypeBadge } from "../components/Badges";
import {
  formatDateShort,
  formatDuration,
  formatNumber,
  languageColor,
  type ViewId,
} from "../utils/format";

interface OverviewViewProps {
  repo: RepoSummary;
  onNavigate: (view: ViewId) => void;
  onOpenFile: (path: string) => void;
}

export function OverviewView({ repo, onNavigate, onOpenFile }: OverviewViewProps) {
  const [depFilter, setDepFilter] = useState("");
  const [showAllDeps, setShowAllDeps] = useState(false);

  const filteredDeps = repo.external_dependencies.filter((d) =>
    depFilter.trim()
      ? d.name.toLowerCase().includes(depFilter.toLowerCase()) ||
        d.ecosystem.toLowerCase().includes(depFilter.toLowerCase())
      : true
  );
  const displayedDeps = showAllDeps ? filteredDeps : filteredDeps.slice(0, 12);

  const docChecklist = [
    { label: "README", present: repo.doc_health.has_readme, path: repo.doc_health.readme_path },
    {
      label: "CONTRIBUTING",
      present: repo.doc_health.has_contributing,
      path: repo.doc_health.contributing_path,
    },
    { label: "LICENSE", present: repo.doc_health.has_license, path: repo.doc_health.license_path },
    { label: "CHANGELOG", present: repo.doc_health.has_changelog, path: null },
  ];

  const docScoreColor =
    repo.doc_health.score >= 75
      ? "var(--emerald)"
      : repo.doc_health.score >= 45
        ? "var(--amber)"
        : "var(--rose)";

  return (
    <div className="view-scroll">
      <div className="view-container">
        {/* Header Strip */}
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 12,
          }}
        >
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <h1 style={{ margin: 0, fontSize: 20, fontWeight: 680, letterSpacing: "-0.02em" }}>
                {repo.name}
              </h1>
              <span className="badge mono">{repo.source_type}</span>
              {repo.branch && <span className="badge badge-accent mono">{repo.branch}</span>}
              {repo.commit_sha && (
                <span className="badge mono">{repo.commit_sha.slice(0, 8)}</span>
              )}
              {repo.github_url && (
                <a
                  href={repo.github_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="btn btn-xs"
                >
                  GitHub <ExternalLink size={11} />
                </a>
              )}
            </div>
            <div className="mono" style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 3 }}>
              {repo.source} · Analyzed {formatDateShort(repo.analyzed_at)}
            </div>
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: 7 }}>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => onNavigate("gps")}
            >
              <Compass size={13} />
              Launch Codebase GPS
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => onNavigate("architecture")}
            >
              <Network size={13} />
              Architecture Map
            </button>
            <button type="button" className="btn btn-sm" onClick={() => onNavigate("radar")}>
              <Radar size={13} />
              Contribution Radar
            </button>
            <button type="button" className="btn btn-sm" onClick={() => onNavigate("impact")}>
              <GitBranch size={13} />
              Change Impact
            </button>
          </div>
        </div>

        {/* Warnings */}
        {repo.warnings.length > 0 && (
          <div className="banner-warning" style={{ padding: "10px 14px", fontSize: 12.5 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 7, fontWeight: 600 }}>
              <AlertTriangle size={14} />
              Analysis Notices ({repo.warnings.length})
            </div>
            <ul style={{ margin: "6px 0 0 18px", padding: 0 }}>
              {repo.warnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          </div>
        )}

        {/* KPI Cards */}
        <div className="kpi-grid">
          <div className="kpi-card">
            <div className="kpi-label">
              <span>Files</span>
              <FileCode2 size={13} />
            </div>
            <div className="kpi-value mono">{formatNumber(repo.total_files)}</div>
            <div className="kpi-sub">
              {formatNumber(repo.analyzed_code_files)} code · {formatNumber(repo.skipped_files)}{" "}
              skipped
            </div>
          </div>

          <div className="kpi-card">
            <div className="kpi-label">
              <span>Lines of Code</span>
              <Code2 size={13} />
            </div>
            <div className="kpi-value mono">{formatNumber(repo.total_loc)}</div>
            <div className="kpi-sub">{repo.languages.length} languages detected</div>
          </div>

          <div className="kpi-card">
            <div className="kpi-label">
              <span>Symbols</span>
              <Layers size={13} />
            </div>
            <div className="kpi-value mono">{formatNumber(repo.total_symbols)}</div>
            <div className="kpi-sub">
              {Math.round(repo.doc_health.symbol_doc_coverage)}% documented
            </div>
          </div>

          <div className="kpi-card">
            <div className="kpi-label">
              <span>Internal Edges</span>
              <Network size={13} />
            </div>
            <div className="kpi-value mono">{formatNumber(repo.total_internal_edges)}</div>
            <div className="kpi-sub">
              {repo.circular_dependencies.length} cycle
              {repo.circular_dependencies.length === 1 ? "" : "s"}
            </div>
          </div>

          <div className="kpi-card">
            <div className="kpi-label">
              <span>External Deps</span>
              <Package size={13} />
            </div>
            <div className="kpi-value mono">{formatNumber(repo.total_external_deps)}</div>
            <div className="kpi-sub">{repo.frameworks.length} frameworks detected</div>
          </div>

          <div className="kpi-card">
            <div className="kpi-label">
              <span>Analysis Time</span>
              <Clock size={13} />
            </div>
            <div className="kpi-value mono">{formatDuration(repo.analysis_time_ms)}</div>
            <div className="kpi-sub">{repo.is_git_repo ? "Git history available" : "Static snapshot"}</div>
          </div>
        </div>

        {/* Languages & Frameworks */}
        <div className="grid-2">
          <div className="card">
            <div className="card-header">
              <h2 className="card-title">Language Distribution</h2>
              <span className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                {repo.languages.length} languages
              </span>
            </div>

            {repo.languages.length === 0 ? (
              <div style={{ color: "var(--text-muted)", fontSize: 12.5 }}>No languages detected.</div>
            ) : (
              <>
                <div className="progress-track" style={{ height: 9, marginBottom: 14 }}>
                  {repo.languages.map((lang) => (
                    <div
                      key={lang.language}
                      style={{
                        width: `${Math.max(lang.percentage, 1)}%`,
                        background: languageColor(lang.language),
                      }}
                      title={`${lang.language}: ${lang.percentage.toFixed(1)}%`}
                    />
                  ))}
                </div>

                <div className="data-table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Language</th>
                        <th>Tier</th>
                        <th style={{ textAlign: "right" }}>Files</th>
                        <th style={{ textAlign: "right" }}>LOC</th>
                        <th style={{ textAlign: "right" }}>Share</th>
                      </tr>
                    </thead>
                    <tbody>
                      {repo.languages.map((lang) => (
                        <tr key={lang.language}>
                          <td>
                            <span style={{ display: "inline-flex", alignItems: "center", gap: 7 }}>
                              <span
                                style={{
                                  width: 8,
                                  height: 8,
                                  borderRadius: "50%",
                                  background: languageColor(lang.language),
                                }}
                              />
                              <span style={{ fontWeight: 550 }}>{lang.language}</span>
                            </span>
                          </td>
                          <td>
                            <span className="badge badge-layer mono">{lang.tier}</span>
                          </td>
                          <td className="mono" style={{ textAlign: "right" }}>
                            {formatNumber(lang.files)}
                          </td>
                          <td className="mono" style={{ textAlign: "right" }}>
                            {formatNumber(lang.loc)}
                          </td>
                          <td className="mono" style={{ textAlign: "right", color: "var(--text-secondary)" }}>
                            {lang.percentage.toFixed(1)}%
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </div>

          <div className="card">
            <div className="card-header">
              <h2 className="card-title">Detected Frameworks &amp; Tooling</h2>
              <span className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                {repo.frameworks.length} detected
              </span>
            </div>

            {repo.frameworks.length === 0 ? (
              <div style={{ color: "var(--text-muted)", fontSize: 12.5 }}>
                No framework signatures detected from manifests or imports.
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {repo.frameworks.map((fw) => (
                  <div
                    key={`${fw.name}-${fw.category}`}
                    style={{
                      padding: "9px 11px",
                      borderRadius: 6,
                      background: "var(--bg-input)",
                      border: "1px solid var(--border-subtle)",
                    }}
                  >
                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: 8,
                        marginBottom: 6,
                      }}
                    >
                      <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                        <span style={{ fontWeight: 600 }}>{fw.name}</span>
                        <span className="badge badge-layer">{fw.category}</span>
                      </div>
                      <AnalysisTypeBadge type={fw.analysis_type} />
                    </div>
                    {fw.evidence.length > 0 && (
                      <div className="chip-row">
                        {fw.evidence.map((ev, idx) => (
                          <button
                            key={`${ev}-${idx}`}
                            type="button"
                            className="file-pill mono"
                            onClick={() => onOpenFile(ev.split(":")[0])}
                            title="Inspect evidence file"
                          >
                            {ev}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Documentation Health & Circular Dependencies */}
        <div className="grid-2">
          <div className="card">
            <div className="card-header">
              <h2 className="card-title">
                <BookOpen size={15} />
                Documentation Health
              </h2>
              <span className="mono" style={{ fontSize: 16, fontWeight: 700, color: docScoreColor }}>
                {Math.round(repo.doc_health.score)}/100
              </span>
            </div>

            <div className="progress-track" style={{ height: 8, marginBottom: 14 }}>
              <div
                className="progress-fill"
                style={{
                  width: `${Math.min(100, Math.max(0, repo.doc_health.score))}%`,
                  background: docScoreColor,
                }}
              />
            </div>

            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginBottom: 12 }}>
              {docChecklist.map((item) => (
                <div
                  key={item.label}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    padding: "7px 10px",
                    borderRadius: 6,
                    background: "var(--bg-input)",
                    border: "1px solid var(--border-subtle)",
                  }}
                >
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12.5 }}>
                    {item.present ? (
                      <CheckCircle2 size={14} style={{ color: "var(--emerald)" }} />
                    ) : (
                      <XCircle size={14} style={{ color: "var(--text-muted)" }} />
                    )}
                    {item.label}
                  </span>
                  {item.path && (
                    <button
                      type="button"
                      className="btn btn-xs mono"
                      onClick={() => onOpenFile(item.path!)}
                    >
                      Open
                    </button>
                  )}
                </div>
              ))}
            </div>

            <div style={{ fontSize: 12, color: "var(--text-secondary)" }}>
              Symbol docstring coverage:{" "}
              <strong className="mono">
                {repo.doc_health.symbol_doc_coverage.toFixed(1)}%
              </strong>{" "}
              · {repo.doc_health.doc_files.length} documentation file
              {repo.doc_health.doc_files.length === 1 ? "" : "s"}
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <h2 className="card-title">
                <RefreshCw size={15} />
                Circular Dependency Alerts
              </h2>
              <span
                className={`badge ${
                  repo.circular_dependencies.length > 0 ? "badge-rose" : "badge-emerald"
                }`}
              >
                {repo.circular_dependencies.length} detected
              </span>
            </div>

            {repo.circular_dependencies.length === 0 ? (
              <div
                style={{
                  padding: "18px 14px",
                  borderRadius: 6,
                  background: "var(--emerald-bg)",
                  border: "1px solid var(--emerald-border)",
                  color: "var(--emerald)",
                  display: "flex",
                  alignItems: "center",
                  gap: 9,
                  fontSize: 12.5,
                }}
              >
                <CheckCircle2 size={16} />
                No circular module dependencies detected in the resolved import graph.
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {repo.circular_dependencies.map((cycle, idx) => (
                  <div
                    key={idx}
                    style={{
                      padding: "9px 11px",
                      borderRadius: 6,
                      background: "var(--rose-bg)",
                      border: "1px solid var(--rose-border)",
                    }}
                  >
                    <div
                      style={{
                        fontSize: 11,
                        fontWeight: 600,
                        color: "var(--rose)",
                        marginBottom: 6,
                      }}
                    >
                      Cycle #{idx + 1} ({cycle.length} modules)
                    </div>
                    <div className="chip-row">
                      {cycle.map((filePath, stepIdx) => (
                        <span
                          key={`${filePath}-${stepIdx}`}
                          style={{ display: "inline-flex", alignItems: "center", gap: 4 }}
                        >
                          <button
                            type="button"
                            className="file-pill mono"
                            onClick={() => onOpenFile(filePath)}
                          >
                            {filePath}
                          </button>
                          <ArrowRight size={11} style={{ color: "var(--rose)" }} />
                        </span>
                      ))}
                      <button
                        type="button"
                        className="file-pill mono"
                        onClick={() => onOpenFile(cycle[0])}
                      >
                        {cycle[0]}
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* External Dependencies */}
        {repo.external_dependencies.length > 0 && (
          <div className="card">
            <div className="card-header">
              <h2 className="card-title">
                <Package size={15} />
                External Dependencies ({repo.external_dependencies.length})
              </h2>
              <input
                type="text"
                className="input mono"
                style={{ width: 220, padding: "4px 8px", fontSize: 12 }}
                value={depFilter}
                onChange={(e) => setDepFilter(e.target.value)}
                placeholder="Filter packages…"
                aria-label="Filter external dependencies"
              />
            </div>

            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Package</th>
                    <th>Ecosystem</th>
                    <th>Version Spec</th>
                    <th>Manifest</th>
                    <th style={{ textAlign: "right" }}>Import Usages</th>
                  </tr>
                </thead>
                <tbody>
                  {displayedDeps.map((dep, idx) => (
                    <tr key={`${dep.name}-${dep.manifest_path}-${idx}`}>
                      <td className="mono" style={{ fontWeight: 550 }}>
                        {dep.name}
                      </td>
                      <td>
                        <span className="badge badge-layer">{dep.ecosystem}</span>
                      </td>
                      <td className="mono" style={{ color: "var(--text-secondary)" }}>
                        {dep.version_spec ?? "—"}
                      </td>
                      <td>
                        <button
                          type="button"
                          className="file-pill mono"
                          onClick={() => onOpenFile(dep.manifest_path)}
                        >
                          {dep.manifest_path}
                        </button>
                      </td>
                      <td className="mono" style={{ textAlign: "right" }}>
                        {formatNumber(dep.usage_count)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {filteredDeps.length > 12 && (
              <div style={{ marginTop: 10, textAlign: "center" }}>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setShowAllDeps((s) => !s)}
                >
                  {showAllDeps
                    ? "Show fewer"
                    : `Show all ${filteredDeps.length} external dependencies`}
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
