import { useEffect, useMemo, useState } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  MarkerType,
  MiniMap,
  Position,
  ReactFlow,
  ReactFlowProvider,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import {
  AlertCircle,
  Eye,
  FolderTree,
  GitBranch,
  Layers,
  Loader2,
  RefreshCw,
  Search,
  Star,
  X,
} from "lucide-react";
import { api } from "../api/client";
import type { GraphNode, GraphResponse } from "../types/repopilot";
import { LayerBadge } from "../components/Badges";
import { languageColor } from "../utils/format";

interface ArchNodeData extends Record<string, unknown> {
  node: GraphNode;
  isSelected: boolean;
  highlightEntry: boolean;
  highlightCycle: boolean;
  inCycle: boolean;
}

type ArchFlowNode = Node<ArchNodeData, "archNode">;

function ArchNode({ data }: NodeProps<ArchFlowNode>) {
  const { node, isSelected, highlightEntry, highlightCycle, inCycle } = data;
  const isCluster = node.node_type === "cluster";

  const complexityColor =
    node.complexity >= 20
      ? "var(--rose)"
      : node.complexity >= 10
        ? "var(--amber)"
        : "var(--emerald)";

  const extraClass = isSelected
    ? "selected-node"
    : highlightCycle && inCycle
      ? "cycle-highlight"
      : highlightEntry && node.is_entry_point
        ? "entry-highlight"
        : "";

  return (
    <div className={`arch-node ${extraClass}`}>
      <Handle type="target" position={Position.Left} />
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 6, minWidth: 0 }}>
          <span
            style={{
              width: 7,
              height: 7,
              borderRadius: "50%",
              background: languageColor(node.language),
              flexShrink: 0,
            }}
          />
          <span className="arch-node-title mono" title={node.path || node.label}>
            {node.label}
          </span>
        </div>
        {node.is_entry_point && (
          <Star
            size={12}
            style={{ color: "var(--emerald)", flexShrink: 0 }}
            aria-label="Entry point"
          />
        )}
      </div>

      <div style={{ display: "flex", alignItems: "center", gap: 5, marginTop: 6, flexWrap: "wrap" }}>
        <LayerBadge layer={node.layer} />
        <span className="mono" style={{ fontSize: 10.5, color: "var(--text-secondary)" }}>
          {node.language}
        </span>
        {isCluster && (
          <span className="badge badge-accent mono" style={{ fontSize: 10 }}>
            {node.file_count} {node.file_count === 1 ? "file" : "files"}
          </span>
        )}
        {node.is_test && (
          <span className="badge badge-sky" style={{ fontSize: 10 }}>
            test
          </span>
        )}
      </div>

      <div className="arch-node-metrics mono">
        <span>{node.loc} LOC</span>
        <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
          <span
            style={{
              width: 6,
              height: 6,
              borderRadius: "50%",
              background: complexityColor,
            }}
          />
          CC {node.complexity}
        </span>
        <span>
          ↓{node.fan_in} ↑{node.fan_out}
        </span>
      </div>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

const nodeTypes = {
  archNode: ArchNode,
};

interface ArchitectureMapViewProps {
  repoId: string;
  onOpenFile: (path: string) => void;
  onInspectImpact: (targetType: "file" | "symbol", targetId: string) => void;
}

function ArchitectureMapInner({
  repoId,
  onOpenFile,
  onInspectImpact,
}: ArchitectureMapViewProps) {
  const [mode, setMode] = useState<"clusters" | "files">("clusters");
  const [selectedCluster, setSelectedCluster] = useState<string>("");
  const [search, setSearch] = useState("");
  const [layerFilter, setLayerFilter] = useState("");
  const [languageFilter, setLanguageFilter] = useState("");
  const [hideTests, setHideTests] = useState(false);
  const [highlightEntry, setHighlightEntry] = useState(true);
  const [highlightCycles, setHighlightCycles] = useState(true);

  const [graph, setGraph] = useState<GraphResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    api
      .getGraph(repoId, {
        mode,
        cluster: mode === "files" && selectedCluster ? selectedCluster : undefined,
        language: languageFilter || undefined,
        layer: layerFilter || undefined,
        search: search.trim() || undefined,
        hide_tests: hideTests || undefined,
      })
      .then((res) => {
        if (!cancelled) {
          setGraph(res);
          setLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load architecture graph");
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [repoId, mode, selectedCluster, languageFilter, layerFilter, search, hideTests]);

  const [knownLanguages, setKnownLanguages] = useState<string[]>([]);

  useEffect(() => {
    setKnownLanguages([]);
  }, [repoId]);

  useEffect(() => {
    if (!graph) return;
    setKnownLanguages((prev) => {
      const merged = new Set(prev);
      for (const n of graph.nodes) {
        if (n.language && n.language !== "Mixed") merged.add(n.language);
      }
      return Array.from(merged).sort();
    });
  }, [graph]);

  const languages = knownLanguages;

  const cycleNodeSet = useMemo(() => {
    const s = new Set<string>();
    if (!graph) return s;
    for (const cycle of graph.cycles) {
      for (const id of cycle) s.add(id);
    }
    for (const edge of graph.edges) {
      if (edge.is_cycle) {
        s.add(edge.source);
        s.add(edge.target);
      }
    }
    return s;
  }, [graph]);

  const { flowNodes, flowEdges } = useMemo(() => {
    if (!graph) return { flowNodes: [] as ArchFlowNode[], flowEdges: [] as Edge[] };

    // Backend applies layer, language, hide_tests, and symbol-aware search filters before truncation.
    const visibleNodes = graph.nodes.filter((n) => {
      if (hideTests && n.is_test) return false;
      if (layerFilter && n.layer !== layerFilter) return false;
      if (languageFilter && n.language !== languageFilter) return false;
      return true;
    });

    const visibleIds = new Set(visibleNodes.map((n) => n.id));
    const allZero =
      visibleNodes.length > 1 && visibleNodes.every((n) => n.x === 0 && n.y === 0);

    const cols = Math.max(1, Math.ceil(Math.sqrt(visibleNodes.length)));
    const fNodes: ArchFlowNode[] = visibleNodes.map((node, idx) => ({
      id: node.id,
      type: "archNode",
      position: allZero
        ? { x: (idx % cols) * 280, y: Math.floor(idx / cols) * 145 }
        : { x: node.x, y: node.y },
      data: {
        node,
        isSelected: selectedNode?.id === node.id,
        highlightEntry,
        highlightCycle: highlightCycles,
        inCycle: cycleNodeSet.has(node.id),
      },
    }));

    const fEdges: Edge[] = graph.edges
      .filter((e) => visibleIds.has(e.source) && visibleIds.has(e.target))
      .map((edge) => {
        const isCycle = edge.is_cycle;
        const isHeuristic =
          edge.analysis_type === "heuristic" || edge.resolution === "internal_heuristic";
        const isVerified =
          edge.analysis_type === "verified_static" || edge.resolution === "internal_verified";

        const stroke =
          isCycle && highlightCycles
            ? "#f43f5e"
            : isHeuristic
              ? "#f59e0b"
              : isVerified
                ? "#3b82f6"
                : "#64748b";

        return {
          id: edge.id,
          source: edge.source,
          target: edge.target,
          label: edge.label || (edge.weight > 1 ? `${edge.weight}` : undefined),
          animated: isCycle && highlightCycles,
          markerEnd: {
            type: MarkerType.ArrowClosed,
            width: 15,
            height: 15,
            color: stroke,
          },
          style: {
            stroke,
            strokeWidth: isCycle && highlightCycles ? 2.2 : edge.weight > 2 ? 2 : 1.5,
            strokeDasharray: isHeuristic ? "5 4" : undefined,
          },
          labelStyle: {
            fill: "var(--text-secondary)",
            fontSize: 10.5,
            fontFamily: "JetBrains Mono, monospace",
          },
          labelBgStyle: {
            fill: "var(--bg-panel)",
            fillOpacity: 0.9,
          },
        };
      });

    return { flowNodes: fNodes, flowEdges: fEdges };
  }, [
    graph,
    hideTests,
    layerFilter,
    languageFilter,
    search,
    selectedNode,
    highlightEntry,
    highlightCycles,
    cycleNodeSet,
  ]);

  const handleNodeClick = (_: React.MouseEvent, rfNode: ArchFlowNode) => {
    const gNode = rfNode.data.node;
    setSelectedNode(gNode);
    if (gNode.node_type === "cluster") {
      setSelectedCluster(gNode.cluster || gNode.label);
      setMode("files");
    } else if (gNode.path) {
      onOpenFile(gNode.path);
    }
  };

  return (
    <div className="view-full">
      {/* Toolbar */}
      <div className="view-toolbar">
        <div className="segmented-toggle" role="group" aria-label="Graph mode">
          <button
            type="button"
            className={`segmented-btn ${mode === "clusters" ? "active" : ""}`}
            onClick={() => {
              setMode("clusters");
              setSelectedCluster("");
              setSelectedNode(null);
            }}
          >
            <FolderTree size={12} />
            Clusters
          </button>
          <button
            type="button"
            className={`segmented-btn ${mode === "files" ? "active" : ""}`}
            onClick={() => {
              setMode("files");
              setSelectedNode(null);
            }}
          >
            <Layers size={12} />
            Files
          </button>
        </div>

        {selectedCluster && mode === "files" && (
          <span className="badge badge-accent mono" style={{ gap: 6 }}>
            Cluster: {selectedCluster}
            <button
              type="button"
              onClick={() => setSelectedCluster("")}
              style={{ border: "none", background: "transparent", padding: 0, display: "flex" }}
              title="Clear cluster drill-down"
            >
              <X size={11} />
            </button>
          </span>
        )}

        <div style={{ position: "relative", display: "flex", alignItems: "center" }}>
          <Search
            size={12}
            style={{ position: "absolute", left: 8, color: "var(--text-muted)", pointerEvents: "none" }}
          />
          <input
            type="text"
            className="input mono"
            style={{ paddingLeft: 26, width: 175, paddingTop: 4, paddingBottom: 4, fontSize: 12 }}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter nodes…"
            aria-label="Filter graph nodes"
          />
        </div>

        <select
          className="select"
          style={{ padding: "4px 8px", fontSize: 12 }}
          value={layerFilter}
          onChange={(e) => setLayerFilter(e.target.value)}
          aria-label="Filter by layer"
        >
          <option value="">All Layers</option>
          {(graph?.layers ?? []).map((layer) => (
            <option key={layer} value={layer}>
              {layer}
            </option>
          ))}
        </select>

        <select
          className="select"
          style={{ padding: "4px 8px", fontSize: 12 }}
          value={languageFilter}
          onChange={(e) => setLanguageFilter(e.target.value)}
          aria-label="Filter by language"
        >
          <option value="">All Languages</option>
          {languages.map((lang) => (
            <option key={lang} value={lang}>
              {lang}
            </option>
          ))}
        </select>

        <button
          type="button"
          className={`chip ${hideTests ? "active" : ""}`}
          onClick={() => setHideTests((v) => !v)}
        >
          Hide Tests
        </button>

        <button
          type="button"
          className={`chip ${highlightEntry ? "active" : ""}`}
          onClick={() => setHighlightEntry((v) => !v)}
        >
          <Star size={11} />
          Entry Points
        </button>

        <button
          type="button"
          className={`chip ${highlightCycles ? "active" : ""}`}
          onClick={() => setHighlightCycles((v) => !v)}
        >
          <RefreshCw size={11} />
          Cycles ({graph?.cycles.length ?? 0})
        </button>

        {graph && (
          <span
            className="mono"
            style={{ marginLeft: "auto", fontSize: 11.5, color: "var(--text-muted)" }}
          >
            {flowNodes.length} / {graph.total_nodes} nodes · {flowEdges.length} edges
          </span>
        )}
      </div>

      {graph?.truncated && (
        <div className="banner banner-info" style={{ padding: "6px 16px", fontSize: 12 }}>
          <span>
            Showing top {graph.returned_nodes} of {graph.total_nodes} nodes for crisp navigation.
            Use Cluster mode or filters to drill into specific modules.
          </span>
        </div>
      )}

      {/* Canvas */}
      <div className="canvas-wrap">
        {loading && (
          <div
            className="empty-state"
            style={{ position: "absolute", inset: 0, zIndex: 20, background: "var(--bg-canvas)" }}
          >
            <Loader2 size={22} className="spin" />
            <span>Rendering architecture graph…</span>
          </div>
        )}

        {error && !loading && (
          <div className="empty-state" style={{ color: "var(--rose)" }}>
            <AlertCircle size={22} />
            <span>{error}</span>
          </div>
        )}

        {!loading && !error && (
          <>
            {selectedNode && selectedNode.node_type === "file" && (
              <div className="canvas-selection-bar">
                <span className="mono" style={{ fontSize: 12, fontWeight: 600 }}>
                  {selectedNode.label}
                </span>
                <button
                  type="button"
                  className="btn btn-xs"
                  onClick={() => onOpenFile(selectedNode.path)}
                >
                  <Eye size={11} />
                  Source
                </button>
                <button
                  type="button"
                  className="btn btn-primary btn-xs"
                  onClick={() => onInspectImpact("file", selectedNode.path)}
                >
                  <GitBranch size={11} />
                  Inspect Blast Radius
                </button>
              </div>
            )}

            <ReactFlow
              nodes={flowNodes}
              edges={flowEdges}
              nodeTypes={nodeTypes}
              onNodeClick={handleNodeClick}
              fitView
              fitViewOptions={{ padding: 0.22 }}
              minZoom={0.15}
              maxZoom={2}
              proOptions={{ hideAttribution: true }}
            >
              <Background variant={BackgroundVariant.Dots} gap={20} size={1} color="var(--grid-dot)" />
              <Controls />
              <MiniMap
                pannable
                zoomable
                bgColor="var(--bg-panel)"
                maskColor="rgba(13, 15, 18, 0.72)"
                nodeColor={(n) => {
                  const data = n.data as ArchNodeData | undefined;
                  if (data?.inCycle && highlightCycles) return "#f43f5e";
                  if (data?.node.is_entry_point && highlightEntry) return "#10b981";
                  return "#3b82f6";
                }}
              />
            </ReactFlow>

            <div className="canvas-legend">
              <span className="legend-item">
                <span className="legend-line" style={{ background: "#3b82f6" }} />
                Verified Static
              </span>
              <span className="legend-item">
                <span
                  className="legend-line"
                  style={{ borderTop: "2px dashed #f59e0b", background: "transparent" }}
                />
                Heuristic
              </span>
              <span className="legend-item">
                <span className="legend-line" style={{ background: "#f43f5e" }} />
                Cycle
              </span>
              <span className="legend-item">
                <Star size={11} style={{ color: "var(--emerald)" }} />
                Entry Point
              </span>
              {mode === "clusters" && (
                <span style={{ color: "var(--accent-text)" }}>
                  Click any cluster to drill into its files
                </span>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

export function ArchitectureMapView(props: ArchitectureMapViewProps) {
  return (
    <ReactFlowProvider>
      <ArchitectureMapInner {...props} />
    </ReactFlowProvider>
  );
}
