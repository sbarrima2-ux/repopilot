import { useState } from "react";
import {
  ArrowRight,
  Compass,
  FolderGit2,
  GitBranch,
  Github,
  Loader2,
  Network,
  Radar,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import type { RepoListItem } from "../types/repopilot";
import { Logo } from "./Logo";
import { formatDateShort, formatNumber, languageColor } from "../utils/format";

interface EmptyLandingProps {
  recentRepos: RepoListItem[];
  isAnalyzing: boolean;
  onAnalyze: (sourceType: "local" | "github", source: string) => void;
  onSelectRepo: (repoId: string) => void;
  onDeleteRepo: (repoId: string) => void;
}

export function EmptyLanding({
  recentRepos,
  isAnalyzing,
  onAnalyze,
  onSelectRepo,
  onDeleteRepo,
}: EmptyLandingProps) {
  const [sourceType, setSourceType] = useState<"local" | "github">("github");
  const [source, setSource] = useState("");

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = source.trim();
    if (!trimmed || isAnalyzing) return;
    onAnalyze(sourceType, trimmed);
  };

  return (
    <div className="landing-wrap">
      <div className="landing-inner">
        <section className="landing-hero">
          <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 14 }}>
            <Logo size={36} />
            <div>
              <h1 style={{ margin: 0, fontSize: 22, fontWeight: 680, letterSpacing: "-0.025em" }}>
                RepoPilot
              </h1>
              <p style={{ margin: 0, fontSize: 13.5, color: "var(--text-secondary)" }}>
                Understand any codebase — static architecture intelligence, zero code execution.
              </p>
            </div>
          </div>

          <form
            onSubmit={handleSubmit}
            style={{
              display: "flex",
              flexDirection: "column",
              gap: 10,
              marginTop: 18,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <div className="segmented-toggle" role="group" aria-label="Landing source type">
                <button
                  type="button"
                  className={`segmented-btn ${sourceType === "github" ? "active" : ""}`}
                  onClick={() => setSourceType("github")}
                >
                  <Github size={13} />
                  Public GitHub URL
                </button>
                <button
                  type="button"
                  className={`segmented-btn ${sourceType === "local" ? "active" : ""}`}
                  onClick={() => setSourceType("local")}
                >
                  <FolderGit2 size={13} />
                  Local Directory Path
                </button>
              </div>
              <span
                style={{
                  fontSize: 11.5,
                  color: "var(--text-muted)",
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 5,
                }}
              >
                <ShieldCheck size={13} style={{ color: "var(--emerald)" }} />
                Read-only AST parsing · Never executes repository scripts or Git hooks
              </span>
            </div>

            <div style={{ display: "flex", gap: 8 }}>
              <input
                type="text"
                className="input mono"
                style={{ flex: 1, padding: "9px 12px", fontSize: 13 }}
                value={source}
                onChange={(e) => setSource(e.target.value)}
                placeholder={
                  sourceType === "github"
                    ? "https://github.com/fastapi/fastapi"
                    : "/path/to/local/repository"
                }
                aria-label="Repository URL or local path"
              />
              <button
                type="submit"
                className="btn btn-primary"
                style={{ padding: "9px 18px" }}
                disabled={isAnalyzing || !source.trim()}
              >
                {isAnalyzing ? <Loader2 size={14} className="spin" /> : <ArrowRight size={14} />}
                {isAnalyzing ? "Analyzing…" : "Analyze Codebase"}
              </button>
            </div>
          </form>
        </section>

        {/* Recent Repositories */}
        {recentRepos.length > 0 && (
          <section>
            <div
              style={{
                fontSize: 11.5,
                fontWeight: 600,
                textTransform: "uppercase",
                letterSpacing: "0.06em",
                color: "var(--text-muted)",
                marginBottom: 10,
              }}
            >
              Recent Analyzed Repositories
            </div>
            <div className="grid-3">
              {recentRepos.map((repo) => (
                <div
                  key={repo.repo_id}
                  className="card card-compact"
                  style={{
                    display: "flex",
                    flexDirection: "column",
                    justifyContent: "space-between",
                    gap: 10,
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                    <button
                      type="button"
                      onClick={() => onSelectRepo(repo.repo_id)}
                      style={{
                        border: "none",
                        background: "transparent",
                        padding: 0,
                        textAlign: "left",
                        flex: 1,
                        minWidth: 0,
                      }}
                    >
                      <div
                        style={{
                          fontWeight: 600,
                          fontSize: 13.5,
                          color: "var(--text-primary)",
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {repo.name}
                      </div>
                      <div
                        className="mono"
                        style={{
                          fontSize: 11,
                          color: "var(--text-muted)",
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                          marginTop: 2,
                        }}
                        title={repo.source}
                      >
                        {repo.source}
                      </div>
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-icon"
                      style={{ width: 24, height: 24 }}
                      title={`Remove ${repo.name}`}
                      onClick={() => onDeleteRepo(repo.repo_id)}
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>

                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      fontSize: 11.5,
                      color: "var(--text-secondary)",
                    }}
                  >
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                      <span
                        style={{
                          width: 7,
                          height: 7,
                          borderRadius: "50%",
                          background: languageColor(repo.primary_language),
                        }}
                      />
                      {repo.primary_language}
                    </span>
                    <span className="mono" style={{ color: "var(--text-muted)" }}>
                      {formatNumber(repo.total_files)} files · {formatNumber(repo.total_loc)} LOC
                    </span>
                  </div>

                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      paddingTop: 8,
                      borderTop: "1px solid var(--border-subtle)",
                    }}
                  >
                    <span style={{ fontSize: 11, color: "var(--text-muted)" }}>
                      {formatDateShort(repo.analyzed_at)}
                    </span>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => onSelectRepo(repo.repo_id)}
                    >
                      Open
                      <ArrowRight size={11} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* 3 Core Architectural Pillars */}
        <section>
          <div
            style={{
              fontSize: 11.5,
              fontWeight: 600,
              textTransform: "uppercase",
              letterSpacing: "0.06em",
              color: "var(--text-muted)",
              marginBottom: 10,
            }}
          >
            Core Capabilities
          </div>
          <div className="grid-3">
            <div className="card">
              <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
                <Network size={16} style={{ color: "var(--accent-text)" }} />
                <h2 className="card-title">Architecture Map</h2>
              </div>
              <p style={{ margin: 0, fontSize: 12.5, color: "var(--text-secondary)" }}>
                Interactive module clusters and file dependency graphs built from Tree-sitter and
                Python AST parsing, explicitly separating verified static edges from heuristics and
                cycles.
              </p>
            </div>

            <div className="card">
              <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
                <Compass size={16} style={{ color: "var(--emerald)" }} />
                <h2 className="card-title">Codebase GPS</h2>
              </div>
              <p style={{ margin: 0, fontSize: 12.5, color: "var(--text-secondary)" }}>
                Evidence-backed architectural landmarks and a persistent, step-by-step onboarding
                route with exact line ranges, key symbols, and why each file matters.
              </p>
            </div>

            <div className="card">
              <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
                <div style={{ display: "inline-flex", gap: 4 }}>
                  <Radar size={16} style={{ color: "var(--amber)" }} />
                  <GitBranch size={16} style={{ color: "var(--rose)" }} />
                </div>
                <h2 className="card-title">Contribution Radar &amp; Impact</h2>
              </div>
              <p style={{ margin: 0, fontSize: 12.5, color: "var(--text-secondary)" }}>
                Ranked starter issues, heuristic doc/test gaps, reverse-BFS blast radius graphs with
                confidence tiers, and Git commit architecture diffs.
              </p>
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
