import { useEffect, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  CheckSquare,
  Compass,
  Cpu,
  Eye,
  FlaskConical,
  GitBranch,
  Layout,
  Loader2,
  Play,
  Plug,
  Settings,
  Square,
} from "lucide-react";
import { api } from "../api/client";
import type { GPSCheckpoint, GPSLandmark, GPSResponse } from "../types/repopilot";
import { AnalysisTypeBadge } from "../components/Badges";

interface CodebaseGPSViewProps {
  repoId: string;
  onOpenFile: (path: string, startLine?: number, endLine?: number) => void;
  onInspectImpact: (targetType: "file" | "symbol", targetId: string) => void;
}

const LANDMARK_ICONS: Record<GPSLandmark["category"], typeof Play> = {
  entry_points: Play,
  connectors: Plug,
  business_logic: Cpu,
  interface: Layout,
  tests: FlaskConical,
  configuration: Settings,
};

export function CodebaseGPSView({
  repoId,
  onOpenFile,
  onInspectImpact,
}: CodebaseGPSViewProps) {
  const [gps, setGps] = useState<GPSResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [routeFilter, setRouteFilter] = useState<"all" | "remaining" | "completed">("all");
  const [savingId, setSavingId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    api
      .getGPS(repoId)
      .then((res) => {
        if (!cancelled) {
          setGps(res);
          setLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load Codebase GPS");
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [repoId]);

  const handleToggleCheckpoint = async (checkpoint: GPSCheckpoint) => {
    if (!gps) return;
    const nextCompleted = !checkpoint.completed;
    setSavingId(checkpoint.id);

    // Optimistic update
    const prevGps = gps;
    const updatedRoute = gps.route.map((c) =>
      c.id === checkpoint.id ? { ...c, completed: nextCompleted } : c
    );
    setGps({
      ...gps,
      route: updatedRoute,
      completed_count: updatedRoute.filter((c) => c.completed).length,
    });

    try {
      const res = await api.updateGPSCheckpoint(repoId, checkpoint.id, nextCompleted);
      if (res && "route" in res && Array.isArray(res.route)) {
        setGps(res);
      }
    } catch (err: unknown) {
      setGps(prevGps);
      setError(err instanceof Error ? err.message : "Failed to persist checkpoint state");
    } finally {
      setSavingId(null);
    }
  };

  if (loading) {
    return (
      <div className="empty-state">
        <Loader2 size={22} className="spin" />
        <span>Computing Codebase GPS landmarks &amp; reading route…</span>
      </div>
    );
  }

  if (error && !gps) {
    return (
      <div className="empty-state" style={{ color: "var(--rose)" }}>
        <AlertCircle size={22} />
        <span>{error}</span>
      </div>
    );
  }

  if (!gps) return null;

  const pct =
    gps.total_checkpoints > 0
      ? Math.round((gps.completed_count / gps.total_checkpoints) * 100)
      : 0;

  const visibleRoute = gps.route.filter((step) => {
    if (routeFilter === "remaining") return !step.completed;
    if (routeFilter === "completed") return step.completed;
    return true;
  });

  return (
    <div className="view-scroll">
      <div className="view-container">
        {/* Header & Progress */}
        <div className="card">
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 12,
              marginBottom: 12,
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
                <Compass size={18} style={{ color: "var(--accent-text)" }} />
                Codebase GPS
              </h1>
              <p className="card-subtitle">
                Evidence-backed architectural landmarks and ordered onboarding route. Checkpoints
                persist automatically in SQLite.
              </p>
            </div>

            <div style={{ textAlign: "right" }}>
              <div className="mono" style={{ fontSize: 14, fontWeight: 650 }}>
                {gps.completed_count} of {gps.total_checkpoints} checkpoints completed ({pct}%)
              </div>
              <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                {gps.landmarks.length} architectural landmarks identified
              </div>
            </div>
          </div>

          <div className="progress-track" style={{ height: 8 }}>
            <div
              className="progress-fill"
              style={{
                width: `${pct}%`,
                background: pct === 100 ? "var(--emerald)" : "var(--accent)",
              }}
            />
          </div>
        </div>

        {error && (
          <div className="banner-warning" style={{ padding: "8px 12px", fontSize: 12 }}>
            {error}
          </div>
        )}

        {/* 6 Architectural Landmarks */}
        <section>
          <div className="card-header" style={{ marginBottom: 10 }}>
            <h2 className="card-title">Architectural Landmarks</h2>
            <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
              Click any file to inspect its source &amp; symbols
            </span>
          </div>

          <div className="grid-3">
            {gps.landmarks.map((landmark) => {
              const Icon = LANDMARK_ICONS[landmark.category] ?? Compass;
              return (
                <div
                  key={landmark.category}
                  className="card card-compact"
                  style={{ display: "flex", flexDirection: "column", gap: 9 }}
                >
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: 6,
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
                      <Icon size={14} style={{ color: "var(--accent-text)" }} />
                      <span style={{ fontWeight: 620, fontSize: 13 }}>{landmark.title}</span>
                    </div>
                    <AnalysisTypeBadge type={landmark.analysis_type} />
                  </div>

                  <p style={{ margin: 0, fontSize: 12, color: "var(--text-secondary)" }}>
                    {landmark.description}
                  </p>

                  {landmark.files.length > 0 && (
                    <div className="chip-row">
                      {landmark.files.slice(0, 6).map((file) => (
                        <button
                          key={file}
                          type="button"
                          className="file-pill mono"
                          onClick={() => onOpenFile(file)}
                        >
                          {file}
                        </button>
                      ))}
                    </div>
                  )}

                  {landmark.evidence.length > 0 && (
                    <div className="evidence-box mono" style={{ fontSize: 11 }}>
                      <div style={{ color: "var(--text-muted)", marginBottom: 2 }}>
                        {landmark.evidence[0].file_path}
                        {landmark.evidence[0].line ? `:${landmark.evidence[0].line}` : ""} —{" "}
                        {landmark.evidence[0].reason}
                      </div>
                      <div style={{ color: "var(--text-primary)" }}>
                        {landmark.evidence[0].snippet}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>

        {/* Interactive Numbered Learning Route */}
        <section>
          <div className="card-header" style={{ marginBottom: 10 }}>
            <h2 className="card-title">Guided Learning Route ({visibleRoute.length})</h2>
            <div className="segmented-toggle" role="group" aria-label="Filter checkpoints">
              <button
                type="button"
                className={`segmented-btn ${routeFilter === "all" ? "active" : ""}`}
                onClick={() => setRouteFilter("all")}
              >
                All ({gps.route.length})
              </button>
              <button
                type="button"
                className={`segmented-btn ${routeFilter === "remaining" ? "active" : ""}`}
                onClick={() => setRouteFilter("remaining")}
              >
                Remaining ({gps.total_checkpoints - gps.completed_count})
              </button>
              <button
                type="button"
                className={`segmented-btn ${routeFilter === "completed" ? "active" : ""}`}
                onClick={() => setRouteFilter("completed")}
              >
                Completed ({gps.completed_count})
              </button>
            </div>
          </div>

          {visibleRoute.length === 0 ? (
            <div className="card empty-state">
              <span>No checkpoints match this filter.</span>
            </div>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {visibleRoute.map((step) => (
                <article
                  key={step.id}
                  className={`gps-step-card ${step.completed ? "completed" : ""}`}
                >
                  <div
                    style={{
                      display: "flex",
                      flexDirection: "column",
                      alignItems: "center",
                      gap: 8,
                    }}
                  >
                    <div className="gps-step-num mono">
                      {String(step.step).padStart(2, "0")}
                    </div>
                    <button
                      type="button"
                      className="btn btn-ghost btn-icon"
                      onClick={() => handleToggleCheckpoint(step)}
                      disabled={savingId === step.id}
                      aria-label={
                        step.completed
                          ? `Mark checkpoint ${step.title} incomplete`
                          : `Mark checkpoint ${step.title} complete`
                      }
                      aria-pressed={step.completed}
                      title={step.completed ? "Completed — click to undo" : "Mark checkpoint done"}
                    >
                      {step.completed ? (
                        <CheckSquare size={18} style={{ color: "var(--emerald)" }} />
                      ) : (
                        <Square size={18} style={{ color: "var(--text-muted)" }} />
                      )}
                    </button>
                  </div>

                  <div style={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column", gap: 9 }}>
                    <div
                      style={{
                        display: "flex",
                        flexWrap: "wrap",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: 8,
                      }}
                    >
                      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                        <h3 style={{ margin: 0, fontSize: 14.5, fontWeight: 620 }}>{step.title}</h3>
                        <span className="badge badge-layer">{step.category}</span>
                        <AnalysisTypeBadge type={step.analysis_type} />
                      </div>

                      <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() =>
                            onOpenFile(step.file_path, step.start_line, step.end_line)
                          }
                        >
                          <Eye size={12} />
                          Open Source
                        </button>
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => onInspectImpact("file", step.file_path)}
                        >
                          <GitBranch size={12} />
                          Trace Impact
                        </button>
                      </div>
                    </div>

                    <div className="mono" style={{ fontSize: 12, color: "var(--accent-text)" }}>
                      {step.file_path}:{step.start_line}–{step.end_line}
                    </div>

                    <p style={{ margin: 0, fontSize: 13, color: "var(--text-primary)" }}>
                      {step.summary}
                    </p>

                    <div className="note-box">
                      <strong style={{ color: "var(--text-primary)", whiteSpace: "nowrap" }}>
                        Why read this:
                      </strong>
                      <span>{step.why_read}</span>
                    </div>

                    {step.evidence.length > 0 && (
                      <div className="evidence-box mono">
                        {step.evidence.map((ev, idx) => (
                          <div key={idx} style={{ marginBottom: idx < step.evidence.length - 1 ? 6 : 0 }}>
                            <div
                              style={{
                                display: "flex",
                                alignItems: "center",
                                justifyContent: "space-between",
                                gap: 8,
                                color: "var(--text-muted)",
                                fontSize: 11,
                              }}
                            >
                              <span>{ev.reason}</span>
                              <button
                                type="button"
                                className="btn btn-ghost btn-xs mono"
                                onClick={() =>
                                  onOpenFile(ev.file_path, ev.line ?? undefined, ev.line ?? undefined)
                                }
                              >
                                {ev.file_path}
                                {ev.line ? `:${ev.line}` : ""}
                              </button>
                            </div>
                            <div style={{ color: "var(--text-primary)", marginTop: 2 }}>
                              {ev.snippet}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}

                    <div
                      style={{
                        display: "flex",
                        flexWrap: "wrap",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: 10,
                      }}
                    >
                      {step.focus_symbols.length > 0 && (
                        <div className="chip-row">
                          <span style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                            Focus symbols:
                          </span>
                          {step.focus_symbols.map((sym) => (
                            <span key={sym} className="badge mono">
                              {sym}
                            </span>
                          ))}
                        </div>
                      )}

                      {step.next_files.length > 0 && (
                        <div className="chip-row">
                          <span
                            style={{
                              fontSize: 11.5,
                              color: "var(--text-muted)",
                              display: "inline-flex",
                              alignItems: "center",
                              gap: 4,
                            }}
                          >
                            Next <ArrowRight size={11} />
                          </span>
                          {step.next_files.map((nf) => (
                            <button
                              key={nf}
                              type="button"
                              className="file-pill mono"
                              onClick={() => onOpenFile(nf)}
                            >
                              {nf}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
