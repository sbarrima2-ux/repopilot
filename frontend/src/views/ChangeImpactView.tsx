import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  ReactFlowProvider,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  ChevronDown,
  ChevronRight,
  Eye,
  GitBranch,
  GitCommit,
  Info,
  Loader2,
  Minus,
  Plus,
  RefreshCw,
  ShieldAlert,
  Star,
} from "lucide-react";
import { api } from "../api/client";
import type {
  CommitInfo,
  CompareResponse,
  GraphNode,
  ImpactResponse,
  TreeNode,
} from "../types/repopilot";
import { AnalysisTypeBadge, ConfidenceBadge, LayerBadge, RiskBadge } from "../components/Badges";
import { flattenTreeFiles, formatDateShort, languageColor } from "../utils/format";

export interface ImpactTarget {
  target_type: "file" | "symbol";
  target_id: string;
}

interface ChangeImpactViewProps {
  repoId: string;
  isGitRepo: boolean;
  tree: TreeNode | null;
  initialTarget: ImpactTarget | null;
  onOpenFile: (path: string) => void;
}

interface ImpactNodeData extends Record<string, unknown> {
  node: GraphNode;
  isTarget: boolean;
  depth?: number;
}

type ImpactFlowNode = Node<ImpactNodeData, "impactNode">;

function ImpactGraphNode({ data }: NodeProps<ImpactFlowNode>) {
  const { node, isTarget, depth } = data;
  return (
    <div className={`arch-node ${isTarget ? "target-node" : ""}`}>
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
        {isTarget ? (
          <span className="badge badge-accent" style={{ fontSize: 10 }}>
            Target
          </span>
        ) : depth !== undefined ? (
          <span className="badge mono" style={{ fontSize: 10 }}>
            D{depth}
          </span>
        ) : null}
      </div>

      <div style={{ display: "flex", alignItems: "center", gap: 5, marginTop: 6, flexWrap: "wrap" }}>
        <LayerBadge layer={node.layer} />
        {node.is_entry_point && (
          <span className="badge badge-emerald" style={{ fontSize: 10 }}>
            Entry
          </span>
        )}
        {node.is_test && (
          <span className="badge badge-sky" style={{ fontSize: 10 }}>
            Test
          </span>
        )}
      </div>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

const impactNodeTypes = {
  impactNode: ImpactGraphNode,
};

function ChangeImpactInner({
  repoId,
  isGitRepo,
  tree,
  initialTarget,
  onOpenFile,
}: ChangeImpactViewProps) {
  const [subTab, setSubTab] = useState<"blast" | "commits">("blast");

  // File selector options from tree
  const fileList = useMemo(() => flattenTreeFiles(tree), [tree]);

  // Blast radius state
  const [targetType, setTargetType] = useState<"file" | "symbol">(
    initialTarget?.target_type ?? "file"
  );
  const [targetId, setTargetId] = useState<string>(
    initialTarget?.target_id ?? fileList[0]?.path ?? ""
  );
  const [maxDepth, setMaxDepth] = useState<number>(4);
  const [impact, setImpact] = useState<ImpactResponse | null>(null);
  const [impactLoading, setImpactLoading] = useState(false);
  const [impactError, setImpactError] = useState<string | null>(null);
  const [expandedRows, setExpandedRows] = useState<Set<string>>(() => new Set());

  // Commits state
  const [commits, setCommits] = useState<CommitInfo[]>([]);
  const [commitsLoading, setCommitsLoading] = useState(false);
  const [commitsError, setCommitsError] = useState<string | null>(null);
  const [baseRef, setBaseRef] = useState("");
  const [headRef, setHeadRef] = useState("");
  const [compareResult, setCompareResult] = useState<CompareResponse | null>(null);
  const [comparing, setComparing] = useState(false);

  const initializedDefaultRef = useRef(false);

  // Sync external initialTarget only when navigated from SourceInspector / ArchitectureMap / GPS
  useEffect(() => {
    if (initialTarget) {
      setTargetType(initialTarget.target_type);
      setTargetId(initialTarget.target_id);
      setSubTab("blast");
      initializedDefaultRef.current = true;
    }
  }, [initialTarget]);

  // Initialize default target once when fileList first becomes available
  useEffect(() => {
    if (!initializedDefaultRef.current && !initialTarget && fileList.length > 0) {
      initializedDefaultRef.current = true;
      const defaultPath = fileList[0].path;
      setTargetId(defaultPath);
      runImpactAnalysis("file", defaultPath, maxDepth);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fileList, initialTarget]);

  const runImpactAnalysis = async (
    type: "file" | "symbol",
    id: string,
    depth: number
  ) => {
    const trimmed = id.trim();
    if (!trimmed) return;
    setImpactLoading(true);
    setImpactError(null);
    try {
      const res = await api.getImpact(repoId, {
        target_type: type,
        target_id: trimmed,
        max_depth: depth,
      });
      setImpact(res);
      setExpandedRows(new Set());
    } catch (err: unknown) {
      setImpactError(err instanceof Error ? err.message : "Failed to compute blast radius");
    } finally {
      setImpactLoading(false);
    }
  };

  // Auto-run when target changes from initialTarget or first load with a file
  useEffect(() => {
    if (subTab === "blast" && targetId.trim()) {
      runImpactAnalysis(targetType, targetId, maxDepth);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [repoId, initialTarget?.target_id, initialTarget?.target_type]);

  // Load commits when switching to commits subtab
  useEffect(() => {
    if (subTab !== "commits" || !isGitRepo) return;
    let cancelled = false;
    setCommitsLoading(true);
    setCommitsError(null);

    api
      .getCommits(repoId, 30)
      .then((res) => {
        if (!cancelled) {
          setCommits(res);
          if (res.length >= 2) {
            setHeadRef(res[0].sha);
            setBaseRef(res[1].sha);
          } else if (res.length === 1) {
            setHeadRef(res[0].sha);
            setBaseRef(res[0].sha);
          }
          setCommitsLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setCommitsError(err instanceof Error ? err.message : "Failed to load Git commits");
          setCommitsLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [repoId, subTab, isGitRepo]);

  const handleCompare = async () => {
    if (!baseRef || !headRef) return;
    setComparing(true);
    setCommitsError(null);
    try {
      const res = await api.compareCommits(repoId, baseRef, headRef);
      setCompareResult(res);
    } catch (err: unknown) {
      setCommitsError(err instanceof Error ? err.message : "Failed to compare commits");
    } finally {
      setComparing(false);
    }
  };

  const { flowNodes, flowEdges } = useMemo(() => {
    if (!impact) return { flowNodes: [] as ImpactFlowNode[], flowEdges: [] as Edge[] };

    const depthMap = new Map<string, number>();
    for (const item of impact.impacted) {
      depthMap.set(item.file_path, item.depth);
    }

    const allZero =
      impact.subgraph_nodes.length > 1 &&
      impact.subgraph_nodes.every((n) => n.x === 0 && n.y === 0);

    const fNodes: ImpactFlowNode[] = impact.subgraph_nodes.map((node, idx) => {
      const isTarget =
        node.id === impact.target_file ||
        node.path === impact.target_file ||
        node.id === impact.target_id;
      const depth = isTarget ? 0 : depthMap.get(node.path) ?? depthMap.get(node.id) ?? 1;
      return {
        id: node.id,
        type: "impactNode",
        position: allZero
          ? { x: depth * 280, y: idx * 110 }
          : { x: node.x, y: node.y },
        data: {
          node,
          isTarget,
          depth,
        },
      };
    });

    const fEdges: Edge[] = impact.subgraph_edges.map((edge) => {
      const isHeuristic =
        edge.analysis_type === "heuristic" || edge.resolution === "internal_heuristic";
      const stroke = edge.is_cycle ? "#f43f5e" : isHeuristic ? "#f59e0b" : "#3b82f6";
      return {
        id: edge.id,
        source: edge.source,
        target: edge.target,
        animated: edge.is_cycle,
        markerEnd: {
          type: MarkerType.ArrowClosed,
          width: 14,
          height: 14,
          color: stroke,
        },
        style: {
          stroke,
          strokeWidth: edge.is_cycle ? 2.2 : 1.6,
          strokeDasharray: isHeuristic ? "5 4" : undefined,
        },
      };
    });

    return { flowNodes: fNodes, flowEdges: fEdges };
  }, [impact]);

  const toggleRow = (filePath: string) => {
    setExpandedRows((prev) => {
      const next = new Set(prev);
      if (next.has(filePath)) next.delete(filePath);
      else next.add(filePath);
      return next;
    });
  };

  return (
    <div className="view-scroll">
      <div className="view-container">
        {/* Header & Sub-tabs */}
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
              <GitBranch size={18} style={{ color: "var(--accent-text)" }} />
              Change Impact
            </h1>
            <p className="card-subtitle">
              Trace reverse dependency blast radius with confidence decay or diff architecture
              across Git commits.
            </p>
          </div>

          <div className="subtabs" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={subTab === "blast"}
              className={`subtab ${subTab === "blast" ? "active" : ""}`}
              onClick={() => setSubTab("blast")}
            >
              <ShieldAlert size={13} />
              Blast Radius Analyzer
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={subTab === "commits"}
              className={`subtab ${subTab === "commits" ? "active" : ""}`}
              onClick={() => setSubTab("commits")}
            >
              <GitCommit size={13} />
              Git Commit Architecture Diff
            </button>
          </div>
        </div>

        {/* SUB-TAB 1: BLAST RADIUS ANALYZER */}
        {subTab === "blast" && (
          <>
            <form
              className="card card-compact"
              onSubmit={(e) => {
                e.preventDefault();
                runImpactAnalysis(targetType, targetId, maxDepth);
              }}
              style={{
                display: "flex",
                flexWrap: "wrap",
                alignItems: "center",
                gap: 10,
              }}
            >
              <div className="segmented-toggle" role="group" aria-label="Impact target type">
                <button
                  type="button"
                  className={`segmented-btn ${targetType === "file" ? "active" : ""}`}
                  onClick={() => setTargetType("file")}
                >
                  File
                </button>
                <button
                  type="button"
                  className={`segmented-btn ${targetType === "symbol" ? "active" : ""}`}
                  onClick={() => setTargetType("symbol")}
                >
                  Symbol
                </button>
              </div>

              <input
                type="text"
                list={targetType === "file" ? "repopilot-files-datalist" : undefined}
                className="input mono"
                style={{ flex: 1, minWidth: 240 }}
                value={targetId}
                onChange={(e) => setTargetId(e.target.value)}
                placeholder={
                  targetType === "file"
                    ? "Select or type file path (e.g. src/app.py)"
                    : "Symbol ID (or launch from Source Inspector)"
                }
                aria-label="Target file or symbol"
              />
              <datalist id="repopilot-files-datalist">
                {fileList.map((f) => (
                  <option key={f.path} value={f.path} />
                ))}
              </datalist>

              <label
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 8,
                  fontSize: 12,
                  color: "var(--text-secondary)",
                }}
              >
                <span>Max Depth:</span>
                <input
                  type="range"
                  min={1}
                  max={5}
                  value={maxDepth}
                  onChange={(e) => setMaxDepth(Number(e.target.value))}
                  aria-label="Maximum traversal depth"
                />
                <span className="badge mono">{maxDepth}</span>
              </label>

              <button
                type="submit"
                className="btn btn-primary btn-sm"
                disabled={impactLoading || !targetId.trim()}
              >
                {impactLoading ? <Loader2 size={13} className="spin" /> : null}
                Analyze Impact
              </button>
            </form>

            {impactError && (
              <div className="banner-warning" style={{ padding: "10px 14px", color: "var(--rose)" }}>
                <AlertCircle size={14} style={{ verticalAlign: "middle", marginRight: 6 }} />
                {impactError}
              </div>
            )}

            {impactLoading && !impact && (
              <div className="card empty-state">
                <Loader2 size={22} className="spin" />
                <span>Computing reverse-BFS blast radius…</span>
              </div>
            )}

            {impact && (
              <>
                {/* Summary Metrics */}
                <div className="kpi-grid">
                  <div className="kpi-card">
                    <div className="kpi-label">Target</div>
                    <div
                      className="mono"
                      style={{
                        fontSize: 13.5,
                        fontWeight: 620,
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                        whiteSpace: "nowrap",
                      }}
                      title={impact.target_label}
                    >
                      {impact.target_label}
                    </div>
                    <button
                      type="button"
                      className="btn btn-ghost btn-xs mono"
                      style={{ alignSelf: "flex-start", paddingLeft: 0 }}
                      onClick={() => onOpenFile(impact.target_file)}
                    >
                      Open {impact.target_file}
                    </button>
                  </div>

                  <div className="kpi-card">
                    <div className="kpi-label">Direct Impact</div>
                    <div className="kpi-value mono">{impact.direct_count}</div>
                    <div className="kpi-sub">Depth 1 dependents</div>
                  </div>

                  <div className="kpi-card">
                    <div className="kpi-label">Indirect Impact</div>
                    <div className="kpi-value mono">{impact.indirect_count}</div>
                    <div className="kpi-sub">Transitive (depth 2–{maxDepth})</div>
                  </div>

                  <div className="kpi-card">
                    <div className="kpi-label">Affected Tests</div>
                    <div className="kpi-value mono">{impact.affected_tests.length}</div>
                    <div className="kpi-sub">Test files in blast radius</div>
                  </div>

                  <div className="kpi-card">
                    <div className="kpi-label">Risk Assessment</div>
                    <div style={{ marginTop: 4 }}>
                      <RiskBadge level={impact.risk_level} />
                    </div>
                    <div className="kpi-sub">{impact.total_impacted} total impacted</div>
                  </div>
                </div>

                {/* Warning Flags */}
                {(impact.touches_entry_point || impact.in_cycle) && (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                    {impact.touches_entry_point && (
                      <span className="badge badge-amber" style={{ padding: "5px 10px" }}>
                        <Star size={12} />
                        Blast radius reaches an application Entry Point
                      </span>
                    )}
                    {impact.in_cycle && (
                      <span className="badge badge-rose" style={{ padding: "5px 10px" }}>
                        <RefreshCw size={12} />
                        Target participates in a Circular Dependency
                      </span>
                    )}
                  </div>
                )}

                {/* Notes */}
                {impact.notes.length > 0 && (
                  <div className="note-box">
                    <Info size={14} style={{ flexShrink: 0, marginTop: 2, color: "var(--accent-text)" }} />
                    <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                      {impact.notes.map((n, i) => (
                        <span key={i}>{n}</span>
                      ))}
                    </div>
                  </div>
                )}

                {/* Interactive Subgraph */}
                {flowNodes.length > 0 && (
                  <div className="card" style={{ padding: 0, overflow: "hidden" }}>
                    <div
                      className="card-header"
                      style={{
                        padding: "10px 14px",
                        marginBottom: 0,
                        borderBottom: "1px solid var(--border)",
                      }}
                    >
                      <h2 className="card-title">Blast Radius Subgraph</h2>
                      <span className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                        {flowNodes.length} nodes · {flowEdges.length} edges
                      </span>
                    </div>
                    <div style={{ height: 340, position: "relative" }}>
                      <ReactFlow
                        key={`${impact.target_id}-${flowNodes.length}`}
                        nodes={flowNodes}
                        edges={flowEdges}
                        nodeTypes={impactNodeTypes}
                        onNodeClick={(_, n) => {
                          if (n.data.node.path) onOpenFile(n.data.node.path);
                        }}
                        fitView
                        fitViewOptions={{ padding: 0.2 }}
                        proOptions={{ hideAttribution: true }}
                      >
                        <Background
                          variant={BackgroundVariant.Dots}
                          gap={18}
                          size={1}
                          color="var(--grid-dot)"
                        />
                        <Controls />
                      </ReactFlow>
                    </div>
                  </div>
                )}

                {/* Expandable Dependency Paths Table */}
                <div className="card">
                  <div className="card-header">
                    <h2 className="card-title">
                      Impacted Files &amp; Dependency Paths ({impact.impacted.length})
                    </h2>
                    <span style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                      Click any row to inspect exact propagation paths
                    </span>
                  </div>

                  {impact.impacted.length === 0 ? (
                    <div style={{ color: "var(--text-secondary)", fontSize: 12.5 }}>
                      No reverse dependents found within depth {maxDepth}.
                    </div>
                  ) : (
                    <div className="data-table-wrap">
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th style={{ width: 28 }}></th>
                            <th>File</th>
                            <th>Layer</th>
                            <th>Depth</th>
                            <th>Relationship</th>
                            <th>Confidence</th>
                            <th>Analysis</th>
                            <th>Flags</th>
                            <th></th>
                          </tr>
                        </thead>
                        <tbody>
                          {impact.impacted.map((item) => {
                            const isExpanded = expandedRows.has(item.file_path);
                            return (
                              <Fragment key={item.file_path}>
                                <tr
                                  className="clickable"
                                  onClick={() => toggleRow(item.file_path)}
                                >
                                  <td>
                                    {isExpanded ? (
                                      <ChevronDown size={13} />
                                    ) : (
                                      <ChevronRight size={13} />
                                    )}
                                  </td>
                                  <td className="mono" style={{ fontWeight: 550 }}>
                                    {item.file_path}
                                  </td>
                                  <td>
                                    <LayerBadge layer={item.layer} />
                                  </td>
                                  <td className="mono">D{item.depth}</td>
                                  <td>
                                    <span className="badge">{item.relationship}</span>
                                  </td>
                                  <td>
                                    <ConfidenceBadge
                                      tier={item.confidence_tier}
                                      confidence={item.confidence}
                                    />
                                  </td>
                                  <td>
                                    <AnalysisTypeBadge type={item.analysis_type} />
                                  </td>
                                  <td>
                                    <div style={{ display: "flex", gap: 4 }}>
                                      {item.is_entry_point && (
                                        <span className="badge badge-emerald">Entry</span>
                                      )}
                                      {item.is_test && <span className="badge badge-sky">Test</span>}
                                    </div>
                                  </td>
                                  <td>
                                    <button
                                      type="button"
                                      className="btn btn-xs"
                                      onClick={(e) => {
                                        e.stopPropagation();
                                        onOpenFile(item.file_path);
                                      }}
                                    >
                                      <Eye size={11} />
                                      Open
                                    </button>
                                  </td>
                                </tr>
                                {isExpanded && (
                                  <tr>
                                    <td colSpan={9} style={{ background: "var(--bg-code)" }}>
                                      <div
                                        style={{
                                          display: "flex",
                                          flexDirection: "column",
                                          gap: 6,
                                          padding: "4px 6px",
                                        }}
                                      >
                                        <div
                                          style={{
                                            fontSize: 11,
                                            fontWeight: 600,
                                            color: "var(--text-muted)",
                                          }}
                                        >
                                          Dependency Propagation Paths ({item.paths.length})
                                        </div>
                                        {item.paths.map((pathChain, pIdx) => (
                                          <div key={pIdx} className="chip-row">
                                            {pathChain.map((stepFile, sIdx) => (
                                              <span
                                                key={`${stepFile}-${sIdx}`}
                                                style={{
                                                  display: "inline-flex",
                                                  alignItems: "center",
                                                  gap: 4,
                                                }}
                                              >
                                                <button
                                                  type="button"
                                                  className="file-pill mono"
                                                  onClick={() => onOpenFile(stepFile)}
                                                >
                                                  {stepFile}
                                                </button>
                                                {sIdx < pathChain.length - 1 && (
                                                  <ArrowRight
                                                    size={11}
                                                    style={{ color: "var(--text-muted)" }}
                                                  />
                                                )}
                                              </span>
                                            ))}
                                          </div>
                                        ))}
                                      </div>
                                    </td>
                                  </tr>
                                )}
                              </Fragment>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              </>
            )}
          </>
        )}

        {/* SUB-TAB 2: GIT COMMIT ARCHITECTURE DIFF */}
        {subTab === "commits" && (
          <>
            {!isGitRepo ? (
              <div className="card empty-state">
                <AlertTriangle size={22} style={{ color: "var(--amber)" }} />
                <div style={{ fontWeight: 600, color: "var(--text-primary)" }}>
                  Git Commit History Unavailable
                </div>
                <span style={{ maxWidth: 480 }}>
                  This repository was analyzed from a snapshot without local `.git` metadata.
                  Analyze a local Git repository to compare architectural deltas between commits.
                </span>
              </div>
            ) : (
              <>
                <div
                  className="card card-compact"
                  style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 10 }}
                >
                  {commitsLoading ? (
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                      <Loader2 size={14} className="spin" />
                      Loading recent commits…
                    </span>
                  ) : (
                    <>
                      <label style={{ display: "flex", alignItems: "center", gap: 6, flex: 1, minWidth: 220 }}>
                        <span style={{ fontSize: 12, color: "var(--text-muted)", whiteSpace: "nowrap" }}>
                          Base:
                        </span>
                        <select
                          className="select mono"
                          style={{ flex: 1, minWidth: 0 }}
                          value={baseRef}
                          onChange={(e) => setBaseRef(e.target.value)}
                          aria-label="Base commit"
                        >
                          {commits.map((c) => (
                            <option key={c.sha} value={c.sha}>
                              {c.short_sha} — {c.message.slice(0, 52)} ({formatDateShort(c.date)})
                            </option>
                          ))}
                        </select>
                      </label>

                      <ArrowRight size={14} style={{ color: "var(--text-muted)" }} />

                      <label style={{ display: "flex", alignItems: "center", gap: 6, flex: 1, minWidth: 220 }}>
                        <span style={{ fontSize: 12, color: "var(--text-muted)", whiteSpace: "nowrap" }}>
                          Head:
                        </span>
                        <select
                          className="select mono"
                          style={{ flex: 1, minWidth: 0 }}
                          value={headRef}
                          onChange={(e) => setHeadRef(e.target.value)}
                          aria-label="Head commit"
                        >
                          {commits.map((c) => (
                            <option key={c.sha} value={c.sha}>
                              {c.short_sha} — {c.message.slice(0, 52)} ({formatDateShort(c.date)})
                            </option>
                          ))}
                        </select>
                      </label>

                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        disabled={comparing || !baseRef || !headRef}
                        onClick={handleCompare}
                      >
                        {comparing ? <Loader2 size={13} className="spin" /> : null}
                        Compare Commits
                      </button>
                    </>
                  )}
                </div>

                {commitsError && (
                  <div className="banner-warning" style={{ padding: "10px 14px", color: "var(--rose)" }}>
                    {commitsError}
                  </div>
                )}

                {compareResult && (
                  <>
                    <div className="card">
                      <div className="card-header">
                        <h2 className="card-title">Architecture Diff Summary</h2>
                        <span className="badge mono">
                          {compareResult.base_ref.slice(0, 8)} → {compareResult.head_ref.slice(0, 8)}
                        </span>
                      </div>
                      <p style={{ margin: 0, fontSize: 13 }}>{compareResult.summary}</p>
                    </div>

                    <div className="kpi-grid">
                      <div className="kpi-card">
                        <div className="kpi-label">LOC Delta</div>
                        <div
                          className="kpi-value mono"
                          style={{
                            color:
                              compareResult.loc_delta > 0
                                ? "var(--emerald)"
                                : compareResult.loc_delta < 0
                                  ? "var(--rose)"
                                  : undefined,
                          }}
                        >
                          {compareResult.loc_delta > 0 ? "+" : ""}
                          {compareResult.loc_delta}
                        </div>
                      </div>
                      <div className="kpi-card">
                        <div className="kpi-label">Complexity Delta</div>
                        <div
                          className="kpi-value mono"
                          style={{
                            color:
                              compareResult.complexity_delta > 0
                                ? "var(--rose)"
                                : compareResult.complexity_delta < 0
                                  ? "var(--emerald)"
                                  : undefined,
                          }}
                        >
                          {compareResult.complexity_delta > 0 ? "+" : ""}
                          {compareResult.complexity_delta}
                        </div>
                      </div>
                      <div className="kpi-card">
                        <div className="kpi-label">Symbol Delta</div>
                        <div className="kpi-value mono">
                          {compareResult.symbol_delta > 0 ? "+" : ""}
                          {compareResult.symbol_delta}
                        </div>
                      </div>
                      <div className="kpi-card">
                        <div className="kpi-label">Files Changed</div>
                        <div className="kpi-value mono">
                          +{compareResult.files_added.length} / ~{compareResult.files_modified.length} / -
                          {compareResult.files_removed.length}
                        </div>
                      </div>
                    </div>

                    <div className="grid-2">
                      <div className="card">
                        <h3 className="card-title" style={{ marginBottom: 10 }}>
                          File Changes
                        </h3>
                        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                          {compareResult.files_added.map((f) => (
                            <button
                              key={`add-${f}`}
                              type="button"
                              className="file-pill mono"
                              style={{ borderColor: "var(--emerald-border)", color: "var(--emerald)" }}
                              onClick={() => onOpenFile(f)}
                            >
                              <Plus size={11} /> {f}
                            </button>
                          ))}
                          {compareResult.files_modified.map((f) => (
                            <button
                              key={`mod-${f}`}
                              type="button"
                              className="file-pill mono"
                              style={{ borderColor: "var(--amber-border)", color: "var(--amber)" }}
                              onClick={() => onOpenFile(f)}
                            >
                              ~ {f}
                            </button>
                          ))}
                          {compareResult.files_removed.map((f) => (
                            <span
                              key={`rem-${f}`}
                              className="file-pill mono"
                              style={{ borderColor: "var(--rose-border)", color: "var(--rose)" }}
                            >
                              <Minus size={11} /> {f}
                            </span>
                          ))}
                          {compareResult.files_added.length === 0 &&
                            compareResult.files_modified.length === 0 &&
                            compareResult.files_removed.length === 0 && (
                              <span style={{ color: "var(--text-muted)", fontSize: 12 }}>
                                No file differences detected.
                              </span>
                            )}
                        </div>
                      </div>

                      <div className="card">
                        <h3 className="card-title" style={{ marginBottom: 10 }}>
                          Dependency Edge Changes
                        </h3>
                        <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                          {compareResult.edges_added.map((e, idx) => (
                            <div
                              key={`ea-${idx}`}
                              className="mono"
                              style={{
                                fontSize: 11.5,
                                color: "var(--emerald)",
                                background: "var(--emerald-bg)",
                                padding: "5px 8px",
                                borderRadius: 5,
                              }}
                            >
                              + {e.source} → {e.target}
                            </div>
                          ))}
                          {compareResult.edges_removed.map((e, idx) => (
                            <div
                              key={`er-${idx}`}
                              className="mono"
                              style={{
                                fontSize: 11.5,
                                color: "var(--rose)",
                                background: "var(--rose-bg)",
                                padding: "5px 8px",
                                borderRadius: 5,
                              }}
                            >
                              - {e.source} → {e.target}
                            </div>
                          ))}
                          {compareResult.edges_added.length === 0 &&
                            compareResult.edges_removed.length === 0 && (
                              <span style={{ color: "var(--text-muted)", fontSize: 12 }}>
                                No dependency edge changes between these commits.
                              </span>
                            )}
                        </div>
                      </div>
                    </div>
                  </>
                )}
              </>
            )}
          </>
        )}
      </div>
    </div>
  );
}

export function ChangeImpactView(props: ChangeImpactViewProps) {
  return (
    <ReactFlowProvider>
      <ChangeImpactInner {...props} />
    </ReactFlowProvider>
  );
}
