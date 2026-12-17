import { useEffect, useRef, useState } from "react";
import {
  ArrowDownLeft,
  ArrowUpRight,
  Check,
  ChevronDown,
  ChevronRight,
  Code2,
  Copy,
  FileWarning,
  GitBranch,
  Loader2,
  X,
} from "lucide-react";
import { api } from "../api/client";
import type { FileDetailResponse, SymbolInfo } from "../types/repopilot";
import { AnalysisTypeBadge, LayerBadge } from "./Badges";
import { languageColor } from "../utils/format";

export interface InspectorTarget {
  path: string;
  startLine?: number;
  endLine?: number;
}

interface SourceInspectorProps {
  repoId: string;
  target: InspectorTarget | null;
  onClose: () => void;
  onOpenFile: (path: string, startLine?: number, endLine?: number) => void;
  onInspectImpact: (targetType: "file" | "symbol", targetId: string) => void;
}

export function SourceInspector({
  repoId,
  target,
  onClose,
  onOpenFile,
  onInspectImpact,
}: SourceInspectorProps) {
  const [detail, setDetail] = useState<FileDetailResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [highlightRange, setHighlightRange] = useState<{ start: number; end: number } | null>(null);
  const [copied, setCopied] = useState(false);
  const [symbolsOpen, setSymbolsOpen] = useState(true);
  const [depsOpen, setDepsOpen] = useState(false);

  const highlightRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!target) {
      setDetail(null);
      return;
    }

    let cancelled = false;
    setLoading(true);
    setError(null);
    setHighlightRange(
      target.startLine
        ? { start: target.startLine, end: target.endLine ?? target.startLine }
        : null
    );

    api
      .getFile(repoId, target.path)
      .then((res) => {
        if (!cancelled) {
          setDetail(res);
          setLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load file details");
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [repoId, target]);

  useEffect(() => {
    if (highlightRef.current && typeof highlightRef.current.scrollIntoView === "function") {
      highlightRef.current.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [detail, highlightRange]);

  if (!target) return null;

  const lines = detail ? detail.content.split("\n") : [];

  const handleCopyPath = async () => {
    try {
      await navigator.clipboard.writeText(target.path);
      setCopied(true);
      setTimeout(() => setCopied(false), 1400);
    } catch {
      // Clipboard unavailable in some contexts
    }
  };

  const handleJumpSymbol = (sym: SymbolInfo) => {
    setHighlightRange({ start: sym.start_line, end: sym.end_line });
  };

  return (
    <aside className="inspector-drawer" aria-label="Source Inspector">
      <div className="inspector-header">
        <div style={{ minWidth: 0, flex: 1 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <span
              style={{
                width: 8,
                height: 8,
                borderRadius: "50%",
                background: languageColor(detail?.file.language),
                flexShrink: 0,
              }}
            />
            <span
              className="mono"
              style={{
                fontWeight: 600,
                fontSize: 13,
                overflow: "hidden",
                textOverflow: "ellipsis",
                whiteSpace: "nowrap",
              }}
              title={target.path}
            >
              {target.path}
            </span>
          </div>
          {detail && (
            <div style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 2 }}>
              Parser: <span className="mono">{detail.file.parser_engine}</span> · Cluster:{" "}
              <span className="mono">{detail.file.cluster}</span>
            </div>
          )}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 4, flexShrink: 0 }}>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => onInspectImpact("file", target.path)}
            title="Inspect Blast Radius for this file"
          >
            <GitBranch size={12} />
            Trace Impact
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-icon"
            onClick={handleCopyPath}
            title="Copy path"
            aria-label="Copy file path"
          >
            {copied ? <Check size={13} style={{ color: "var(--emerald)" }} /> : <Copy size={13} />}
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-icon"
            onClick={onClose}
            title="Close inspector (Esc)"
            aria-label="Close source inspector"
          >
            <X size={15} />
          </button>
        </div>
      </div>

      {loading && (
        <div className="empty-state">
          <Loader2 size={20} className="spin" />
          <span>Loading file metadata &amp; source…</span>
        </div>
      )}

      {error && (
        <div className="empty-state" style={{ color: "var(--rose)" }}>
          <FileWarning size={20} />
          <span>{error}</span>
        </div>
      )}

      {!loading && !error && detail && (
        <>
          <div className="inspector-meta">
            <LayerBadge layer={detail.file.layer} />
            <span className="badge mono">{detail.file.language}</span>
            <span className="badge mono">{detail.file.loc} LOC</span>
            <span
              className={`badge mono ${
                detail.file.complexity >= 20
                  ? "badge-rose"
                  : detail.file.complexity >= 10
                    ? "badge-amber"
                    : ""
              }`}
            >
              CC {detail.file.complexity}
            </span>
            <span className="badge mono" title="Files importing this file">
              Fan-In {detail.file.fan_in}
            </span>
            <span className="badge mono" title="Internal files imported by this file">
              Fan-Out {detail.file.fan_out}
            </span>
            {detail.file.is_entry_point && <span className="badge badge-emerald">Entry Point</span>}
            {detail.file.is_test && <span className="badge badge-sky">Test</span>}
            {detail.stale && <span className="badge badge-amber">Stale on disk</span>}
          </div>

          {detail.stale && detail.stale_reason && (
            <div
              role="status"
              style={{
                padding: "8px 14px",
                background: "var(--amber-bg)",
                borderBottom: "1px solid var(--amber-border)",
                color: "var(--amber)",
                fontSize: 12,
              }}
            >
              {detail.stale_reason}
            </div>
          )}

          <div className="inspector-body">
            {/* Symbols Section */}
            <div className="inspector-section">
              <button
                type="button"
                className="inspector-section-toggle"
                onClick={() => setSymbolsOpen((o) => !o)}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                  <Code2 size={13} />
                  Extracted Symbols ({detail.file.symbols.length})
                </span>
                {symbolsOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
              </button>

              {symbolsOpen && (
                <div
                  style={{
                    maxHeight: 200,
                    overflowY: "auto",
                    padding: "4px 10px 10px",
                    display: "flex",
                    flexDirection: "column",
                    gap: 4,
                  }}
                >
                  {detail.file.symbols.length === 0 ? (
                    <div style={{ fontSize: 12, color: "var(--text-muted)", padding: "4px 4px" }}>
                      No symbols extracted from this file.
                    </div>
                  ) : (
                    detail.file.symbols.map((sym) => (
                      <div
                        key={sym.id}
                        style={{
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "space-between",
                          gap: 8,
                          padding: "5px 8px",
                          borderRadius: 5,
                          background: "var(--bg-card)",
                          border: "1px solid var(--border-subtle)",
                        }}
                      >
                        <button
                          type="button"
                          onClick={() => handleJumpSymbol(sym)}
                          style={{
                            border: "none",
                            background: "transparent",
                            textAlign: "left",
                            flex: 1,
                            minWidth: 0,
                            padding: 0,
                            display: "flex",
                            alignItems: "center",
                            gap: 6,
                          }}
                          title={`Jump to L${sym.start_line}–L${sym.end_line}`}
                        >
                          <span className="badge badge-layer mono">{sym.kind}</span>
                          <span
                            className="mono"
                            style={{
                              fontSize: 12,
                              fontWeight: 550,
                              overflow: "hidden",
                              textOverflow: "ellipsis",
                              whiteSpace: "nowrap",
                            }}
                          >
                            {sym.parent ? `${sym.parent}.${sym.name}` : sym.name}
                          </span>
                          <span className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
                            L{sym.start_line}–{sym.end_line}
                          </span>
                        </button>

                        <div style={{ display: "flex", alignItems: "center", gap: 5, flexShrink: 0 }}>
                          <span
                            className={`badge mono ${
                              sym.complexity >= 10
                                ? "badge-rose"
                                : sym.complexity >= 6
                                  ? "badge-amber"
                                  : ""
                            }`}
                          >
                            CC {sym.complexity}
                          </span>
                          <button
                            type="button"
                            className="btn btn-xs"
                            onClick={() => onInspectImpact("symbol", sym.id)}
                            title={`Trace Change Impact for ${sym.name}`}
                          >
                            <GitBranch size={10} />
                            Impact
                          </button>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              )}
            </div>

            {/* Direct Dependencies & Dependents */}
            <div className="inspector-section">
              <button
                type="button"
                className="inspector-section-toggle"
                onClick={() => setDepsOpen((o) => !o)}
              >
                <span>
                  Imports ({detail.dependencies.length}) &amp; Dependents ({detail.dependents.length})
                </span>
                {depsOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
              </button>

              {depsOpen && (
                <div style={{ padding: "8px 14px 12px", display: "flex", flexDirection: "column", gap: 10 }}>
                  <div>
                    <div
                      style={{
                        fontSize: 11,
                        fontWeight: 600,
                        color: "var(--text-muted)",
                        marginBottom: 5,
                        display: "flex",
                        alignItems: "center",
                        gap: 4,
                      }}
                    >
                      <ArrowUpRight size={12} /> Direct Internal Imports ({detail.dependencies.length})
                    </div>
                    {detail.dependencies.length === 0 ? (
                      <span style={{ fontSize: 11.5, color: "var(--text-muted)" }}>None</span>
                    ) : (
                      <div className="chip-row">
                        {detail.dependencies.map((dep) => (
                          <button
                            key={dep}
                            type="button"
                            className="file-pill mono"
                            onClick={() => onOpenFile(dep)}
                          >
                            {dep}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  <div>
                    <div
                      style={{
                        fontSize: 11,
                        fontWeight: 600,
                        color: "var(--text-muted)",
                        marginBottom: 5,
                        display: "flex",
                        alignItems: "center",
                        gap: 4,
                      }}
                    >
                      <ArrowDownLeft size={12} /> Imported By / Dependents ({detail.dependents.length})
                    </div>
                    {detail.dependents.length === 0 ? (
                      <span style={{ fontSize: 11.5, color: "var(--text-muted)" }}>None</span>
                    ) : (
                      <div className="chip-row">
                        {detail.dependents.map((dep) => (
                          <button
                            key={dep}
                            type="button"
                            className="file-pill mono"
                            onClick={() => onOpenFile(dep)}
                          >
                            {dep}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  {detail.file.imports.length > 0 && (
                    <div>
                      <div
                        style={{
                          fontSize: 11,
                          fontWeight: 600,
                          color: "var(--text-muted)",
                          marginBottom: 5,
                        }}
                      >
                        Raw Import Statements ({detail.file.imports.length})
                      </div>
                      <div style={{ display: "flex", flexDirection: "column", gap: 4, maxHeight: 130, overflowY: "auto" }}>
                        {detail.file.imports.map((imp, idx) => (
                          <div
                            key={`${imp.line}-${imp.raw_specifier}-${idx}`}
                            style={{
                              display: "flex",
                              alignItems: "center",
                              justifyContent: "space-between",
                              gap: 8,
                              fontSize: 11.5,
                              padding: "3px 6px",
                              background: "var(--bg-code)",
                              borderRadius: 4,
                            }}
                          >
                            <span className="mono" style={{ overflow: "hidden", textOverflow: "ellipsis" }}>
                              L{imp.line}: {imp.raw_specifier}
                            </span>
                            <AnalysisTypeBadge type={imp.analysis_type} />
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>

            {/* Source Preview */}
            <div style={{ flex: 1, display: "flex", flexDirection: "column" }}>
              {detail.truncated && (
                <div
                  className="banner-warning"
                  style={{ margin: "10px 14px 4px", padding: "6px 10px", fontSize: 11.5 }}
                >
                  Source preview truncated for safety &amp; responsiveness.
                </div>
              )}
              <div className="code-viewer mono">
                {lines.map((lineText, idx) => {
                  const lineNum = idx + 1;
                  const isHighlighted =
                    highlightRange !== null &&
                    lineNum >= highlightRange.start &&
                    lineNum <= highlightRange.end;
                  const isAnchor = highlightRange !== null && lineNum === highlightRange.start;
                  return (
                    <div
                      key={lineNum}
                      ref={isAnchor ? highlightRef : undefined}
                      className={`code-line ${isHighlighted ? "highlighted" : ""}`}
                    >
                      <span className="code-gutter">{lineNum}</span>
                      <span className="code-text">{lineText}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </>
      )}
    </aside>
  );
}
