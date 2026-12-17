import { useEffect, useMemo, useState } from "react";
import { AlertCircle, ArrowUpDown, Flame, Loader2 } from "lucide-react";
import { api } from "../api/client";
import type { HeatmapFile, HeatmapResponse } from "../types/repopilot";
import { LayerBadge, RiskBadge } from "../components/Badges";
import { formatNumber } from "../utils/format";

interface ComplexityHeatmapViewProps {
  repoId: string;
  onOpenFile: (path: string, startLine?: number, endLine?: number) => void;
}

type SortField =
  | "path"
  | "layer"
  | "loc"
  | "complexity"
  | "max_symbol_complexity"
  | "fan_in"
  | "fan_out"
  | "hotspot_score";

export function ComplexityHeatmapView({ repoId, onOpenFile }: ComplexityHeatmapViewProps) {
  const [heatmap, setHeatmap] = useState<HeatmapResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [layerFilter, setLayerFilter] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [sortField, setSortField] = useState<SortField>("hotspot_score");
  const [sortAsc, setSortAsc] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    api
      .getHeatmap(repoId)
      .then((res) => {
        if (!cancelled) {
          setHeatmap(res);
          setLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load complexity heatmap");
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [repoId]);

  const layers = useMemo(() => {
    if (!heatmap) return [];
    return Array.from(new Set(heatmap.files.map((f) => f.layer).filter(Boolean))).sort();
  }, [heatmap]);

  const filteredSortedFiles = useMemo(() => {
    if (!heatmap) return [];
    const filtered = heatmap.files.filter((f) => {
      if (layerFilter && f.layer !== layerFilter) return false;
      if (riskFilter && f.risk_level !== riskFilter) return false;
      return true;
    });

    return [...filtered].sort((a, b) => {
      const av = a[sortField];
      const bv = b[sortField];
      if (typeof av === "string" && typeof bv === "string") {
        return sortAsc ? av.localeCompare(bv) : bv.localeCompare(av);
      }
      return sortAsc ? Number(av) - Number(bv) : Number(bv) - Number(av);
    });
  }, [heatmap, layerFilter, riskFilter, sortField, sortAsc]);

  const handleSort = (field: SortField) => {
    if (sortField === field) {
      setSortAsc((a) => !a);
    } else {
      setSortField(field);
      setSortAsc(false);
    }
  };

  if (loading) {
    return (
      <div className="empty-state">
        <Loader2 size={22} className="spin" />
        <span>Computing complexity &amp; coupling hotspots…</span>
      </div>
    );
  }

  if (error || !heatmap) {
    return (
      <div className="empty-state" style={{ color: "var(--rose)" }}>
        <AlertCircle size={22} />
        <span>{error ?? "Unable to load heatmap."}</span>
      </div>
    );
  }

  const highRiskCount = heatmap.files.filter(
    (f) => f.risk_level === "high" || f.risk_level === "critical"
  ).length;

  const maxLoc = Math.max(1, ...filteredSortedFiles.map((f) => f.loc));

  const tileWeight = (f: HeatmapFile) => {
    const ratio = Math.sqrt(Math.max(f.loc, 10) / maxLoc);
    return Math.max(1, Math.round(ratio * 4));
  };

  return (
    <div className="view-scroll">
      <div className="view-container">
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
              <Flame size={18} style={{ color: "var(--rose)" }} />
              Complexity Heatmap
            </h1>
            <p className="card-subtitle">
              Proportional file hotspots combining cyclomatic complexity, size, and structural
              coupling.
            </p>
          </div>

          <div style={{ display: "flex", gap: 8 }}>
            <select
              className="select"
              value={layerFilter}
              onChange={(e) => setLayerFilter(e.target.value)}
              aria-label="Filter heatmap by layer"
            >
              <option value="">All Layers</option>
              {layers.map((l) => (
                <option key={l} value={l}>
                  {l}
                </option>
              ))}
            </select>
            <select
              className="select"
              value={riskFilter}
              onChange={(e) => setRiskFilter(e.target.value)}
              aria-label="Filter heatmap by risk"
            >
              <option value="">All Risk Levels</option>
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="moderate">Moderate</option>
              <option value="low">Low</option>
            </select>
          </div>
        </div>

        {/* KPIs */}
        <div className="kpi-grid">
          <div className="kpi-card">
            <div className="kpi-label">Analyzed Files</div>
            <div className="kpi-value mono">{formatNumber(heatmap.files.length)}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Max Complexity</div>
            <div className="kpi-value mono">{heatmap.max_complexity}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">Avg Complexity</div>
            <div className="kpi-value mono">{heatmap.avg_complexity.toFixed(1)}</div>
          </div>
          <div className="kpi-card">
            <div className="kpi-label">High / Critical</div>
            <div
              className="kpi-value mono"
              style={{ color: highRiskCount > 0 ? "var(--rose)" : "var(--emerald)" }}
            >
              {highRiskCount}
            </div>
          </div>
        </div>

        {/* Visual Proportional Tile Heatmap Grid */}
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Proportional Hotspot Map ({filteredSortedFiles.length})</h2>
            <span style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
              Tile area scales with LOC · Click any module to inspect source
            </span>
          </div>

          {filteredSortedFiles.length === 0 ? (
            <div style={{ color: "var(--text-muted)", fontSize: 12.5 }}>
              No files match the active filters.
            </div>
          ) : (
            <div className="heatmap-grid">
              {filteredSortedFiles.slice(0, 60).map((f) => {
                const fileName = f.path.split("/").pop() ?? f.path;
                return (
                  <button
                    key={f.path}
                    type="button"
                    className={`heatmap-tile risk-${f.risk_level}`}
                    style={{ flexGrow: tileWeight(f), flexBasis: `${130 + tileWeight(f) * 32}px` }}
                    onClick={() => onOpenFile(f.path)}
                    title={`${f.path} — ${f.loc} LOC, CC ${f.complexity}, Hotspot ${f.hotspot_score.toFixed(1)}`}
                  >
                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        gap: 6,
                        width: "100%",
                      }}
                    >
                      <span
                        className="mono"
                        style={{
                          fontWeight: 600,
                          fontSize: 12,
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {fileName}
                      </span>
                      <span className="mono" style={{ fontSize: 11, fontWeight: 650 }}>
                        {f.hotspot_score.toFixed(1)}
                      </span>
                    </div>
                    <div
                      className="mono"
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        width: "100%",
                        fontSize: 10.5,
                        color: "var(--text-secondary)",
                      }}
                    >
                      <span>{f.loc} LOC</span>
                      <span>CC {f.complexity}</span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Sortable File Hotspots Table */}
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">File Hotspots Table</h2>
          </div>

          <div className="data-table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th className="sortable" onClick={() => handleSort("path")}>
                    File <ArrowUpDown size={10} />
                  </th>
                  <th className="sortable" onClick={() => handleSort("layer")}>
                    Layer
                  </th>
                  <th className="sortable" onClick={() => handleSort("loc")} style={{ textAlign: "right" }}>
                    LOC
                  </th>
                  <th
                    className="sortable"
                    onClick={() => handleSort("complexity")}
                    style={{ textAlign: "right" }}
                  >
                    Complexity
                  </th>
                  <th
                    className="sortable"
                    onClick={() => handleSort("max_symbol_complexity")}
                    style={{ textAlign: "right" }}
                  >
                    Max Fn
                  </th>
                  <th
                    className="sortable"
                    onClick={() => handleSort("fan_in")}
                    style={{ textAlign: "right" }}
                  >
                    Fan-In
                  </th>
                  <th
                    className="sortable"
                    onClick={() => handleSort("fan_out")}
                    style={{ textAlign: "right" }}
                  >
                    Fan-Out
                  </th>
                  <th
                    className="sortable"
                    onClick={() => handleSort("hotspot_score")}
                    style={{ textAlign: "right" }}
                  >
                    Score
                  </th>
                  <th>Risk</th>
                </tr>
              </thead>
              <tbody>
                {filteredSortedFiles.map((f) => (
                  <tr key={f.path} className="clickable" onClick={() => onOpenFile(f.path)}>
                    <td className="mono" style={{ fontWeight: 550 }}>
                      {f.path}
                    </td>
                    <td>
                      <LayerBadge layer={f.layer} />
                    </td>
                    <td className="mono" style={{ textAlign: "right" }}>
                      {formatNumber(f.loc)}
                    </td>
                    <td className="mono" style={{ textAlign: "right" }}>
                      {f.complexity}
                    </td>
                    <td className="mono" style={{ textAlign: "right" }}>
                      {f.max_symbol_complexity}
                    </td>
                    <td className="mono" style={{ textAlign: "right" }}>
                      {f.fan_in}
                    </td>
                    <td className="mono" style={{ textAlign: "right" }}>
                      {f.fan_out}
                    </td>
                    <td className="mono" style={{ textAlign: "right", fontWeight: 600 }}>
                      {f.hotspot_score.toFixed(1)}
                    </td>
                    <td>
                      <RiskBadge level={f.risk_level} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Top Complex Functions Table */}
        <div className="card">
          <div className="card-header">
            <h2 className="card-title">Top Complex Functions ({heatmap.top_functions.length})</h2>
            <span style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
              Click any function to jump directly to its definition
            </span>
          </div>

          {heatmap.top_functions.length === 0 ? (
            <div style={{ color: "var(--text-muted)", fontSize: 12.5 }}>
              No functions recorded in complexity index.
            </div>
          ) : (
            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Symbol</th>
                    <th>Kind</th>
                    <th>Location</th>
                    <th style={{ textAlign: "right" }}>Complexity</th>
                    <th style={{ textAlign: "right" }}>LOC</th>
                    <th>Docstring</th>
                  </tr>
                </thead>
                <tbody>
                  {heatmap.top_functions.map((fn) => (
                    <tr
                      key={fn.id}
                      className="clickable"
                      onClick={() => onOpenFile(fn.file_path, fn.start_line, fn.end_line)}
                    >
                      <td className="mono" style={{ fontWeight: 600 }}>
                        {fn.name}
                      </td>
                      <td>
                        <span className="badge badge-layer mono">{fn.kind}</span>
                      </td>
                      <td className="mono" style={{ color: "var(--accent-text)" }}>
                        {fn.file_path}:{fn.start_line}–{fn.end_line}
                      </td>
                      <td className="mono" style={{ textAlign: "right", fontWeight: 650 }}>
                        {fn.complexity}
                      </td>
                      <td className="mono" style={{ textAlign: "right" }}>
                        {fn.loc}
                      </td>
                      <td>
                        <span className={`badge ${fn.has_docstring ? "badge-emerald" : "badge-amber"}`}>
                          {fn.has_docstring ? "Documented" : "Missing"}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
