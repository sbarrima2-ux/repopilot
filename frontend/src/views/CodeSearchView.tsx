import { useEffect, useRef, useState } from "react";
import { AlertCircle, Code2, FileCode2, Loader2, Search, Terminal } from "lucide-react";
import { api } from "../api/client";
import type { SearchMatch, SearchResponse } from "../types/repopilot";
import { languageColor } from "../utils/format";

interface CodeSearchViewProps {
  repoId: string;
  focusTrigger: number;
  onOpenFile: (path: string, startLine?: number, endLine?: number) => void;
}

function highlightText(text: string, query: string) {
  const q = query.trim();
  if (!q) return text;
  const escaped = q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const parts = text.split(new RegExp(`(${escaped})`, "gi"));
  return parts.map((part, idx) =>
    part.toLowerCase() === q.toLowerCase() ? (
      <mark key={idx} className="search-hl">
        {part}
      </mark>
    ) : (
      <span key={idx}>{part}</span>
    )
  );
}

export function CodeSearchView({ repoId, focusTrigger, onOpenFile }: CodeSearchViewProps) {
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState<"all" | "file" | "symbol" | "code">("all");
  const [result, setResult] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, [focusTrigger]);

  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setResult(null);
      setError(null);
      setLoading(false);
      return;
    }

    let cancelled = false;
    const timer = setTimeout(() => {
      setLoading(true);
      setError(null);
      api
        .searchRepo(repoId, trimmed, kind)
        .then((res) => {
          if (!cancelled) {
            setResult(res);
            setLoading(false);
          }
        })
        .catch((err: unknown) => {
          if (!cancelled) {
            setError(err instanceof Error ? err.message : "Search failed");
            setLoading(false);
          }
        });
    }, 180);

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [repoId, query, kind]);

  const kindIcon = (k: SearchMatch["kind"]) => {
    if (k === "file") return <FileCode2 size={13} style={{ color: "var(--accent-text)" }} />;
    if (k === "symbol") return <Code2 size={13} style={{ color: "var(--emerald)" }} />;
    return <Terminal size={13} style={{ color: "var(--amber)" }} />;
  };

  return (
    <div className="view-scroll">
      <div className="view-container">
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
            <Search size={18} style={{ color: "var(--accent-text)" }} />
            Code Search
          </h1>
          <p className="card-subtitle">
            Instant search across file paths, extracted AST symbols, and indexed source lines.
          </p>
        </div>

        {/* Search Controls */}
        <div
          className="card card-compact"
          style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10 }}
        >
          <div style={{ position: "relative", flex: 1, minWidth: 240, display: "flex", alignItems: "center" }}>
            <Search
              size={14}
              style={{ position: "absolute", left: 10, color: "var(--text-muted)", pointerEvents: "none" }}
            />
            <input
              ref={inputRef}
              type="text"
              className="input mono"
              style={{ width: "100%", paddingLeft: 32, paddingTop: 8, paddingBottom: 8 }}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search files, functions, classes, or code lines…"
              aria-label="Search codebase"
            />
          </div>

          <div className="segmented-toggle" role="group" aria-label="Search scope">
            {(["all", "file", "symbol", "code"] as const).map((k) => (
              <button
                key={k}
                type="button"
                className={`segmented-btn ${kind === k ? "active" : ""}`}
                onClick={() => setKind(k)}
              >
                {k === "all" ? "All" : k === "file" ? "Files" : k === "symbol" ? "Symbols" : "Code"}
              </button>
            ))}
          </div>
        </div>

        {loading && (
          <div className="empty-state">
            <Loader2 size={20} className="spin" />
            <span>Searching repository index…</span>
          </div>
        )}

        {error && (
          <div className="empty-state" style={{ color: "var(--rose)" }}>
            <AlertCircle size={20} />
            <span>{error}</span>
          </div>
        )}

        {!loading && !error && !query.trim() && (
          <div className="card empty-state">
            <Search size={24} style={{ color: "var(--text-muted)" }} />
            <span>Type a filename, symbol name, or code fragment to search.</span>
            <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
              Tip: Press <span className="kbd">/</span> or <span className="kbd">⌘K</span> anywhere
              to jump straight here.
            </span>
          </div>
        )}

        {!loading && !error && result && (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
              Showing <strong className="mono">{result.matches.length}</strong> of{" "}
              <strong className="mono">{result.total}</strong> matches for{" "}
              <span className="mono">"{result.query}"</span>
            </div>

            {result.matches.length === 0 ? (
              <div className="card empty-state">
                <span>No results found for "{result.query}".</span>
              </div>
            ) : (
              result.matches.map((match, idx) => (
                <button
                  key={`${match.kind}-${match.file_path}-${match.line ?? 0}-${idx}`}
                  type="button"
                  className="card card-compact"
                  style={{
                    textAlign: "left",
                    display: "flex",
                    flexDirection: "column",
                    gap: 6,
                  }}
                  onClick={() =>
                    onOpenFile(
                      match.file_path,
                      match.line ?? undefined,
                      match.line ?? undefined
                    )
                  }
                >
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      gap: 8,
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: 7, minWidth: 0 }}>
                      {kindIcon(match.kind)}
                      <span className="mono" style={{ fontWeight: 600, fontSize: 12.5 }}>
                        {highlightText(match.name, result.query)}
                      </span>
                      {match.symbol_kind && (
                        <span className="badge badge-layer mono">{match.symbol_kind}</span>
                      )}
                      <span className="badge">{match.kind}</span>
                    </div>

                    <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
                      <span
                        style={{
                          display: "inline-flex",
                          alignItems: "center",
                          gap: 5,
                          fontSize: 11.5,
                          color: "var(--text-muted)",
                        }}
                      >
                        <span
                          style={{
                            width: 6,
                            height: 6,
                            borderRadius: "50%",
                            background: languageColor(match.language),
                          }}
                        />
                        {match.language}
                      </span>
                      <span className="mono" style={{ fontSize: 11.5, color: "var(--accent-text)" }}>
                        {match.file_path}
                        {match.line ? `:${match.line}` : ""}
                      </span>
                    </div>
                  </div>

                  {match.snippet && (
                    <div className="evidence-box mono" style={{ padding: "5px 9px", fontSize: 11.5 }}>
                      {highlightText(match.snippet, result.query)}
                    </div>
                  )}
                </button>
              ))
            )}
          </div>
        )}
      </div>
    </div>
  );
}
