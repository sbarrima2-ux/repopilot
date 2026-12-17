import { useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Compass,
  FileCode2,
  Flame,
  Folder,
  FolderOpen,
  GitBranch,
  LayoutDashboard,
  Network,
  Radar,
  Search,
  Star,
} from "lucide-react";
import type { TreeNode } from "../types/repopilot";
import { languageColor, type ViewId } from "../utils/format";

interface SidebarProps {
  activeView: ViewId;
  onSelectView: (view: ViewId) => void;
  tree: TreeNode | null;
  selectedFilePath: string | null;
  onSelectFile: (path: string) => void;
}

const NAV_ITEMS: Array<{
  id: ViewId;
  label: string;
  shortcut: string;
  icon: typeof LayoutDashboard;
}> = [
  { id: "overview", label: "Overview", shortcut: "1", icon: LayoutDashboard },
  { id: "architecture", label: "Architecture Map", shortcut: "2", icon: Network },
  { id: "gps", label: "Codebase GPS", shortcut: "3", icon: Compass },
  { id: "radar", label: "Contribution Radar", shortcut: "4", icon: Radar },
  { id: "impact", label: "Change Impact", shortcut: "5", icon: GitBranch },
  { id: "heatmap", label: "Complexity Heatmap", shortcut: "6", icon: Flame },
  { id: "search", label: "Code Search", shortcut: "7", icon: Search },
];

function filterTreeNode(node: TreeNode, query: string): TreeNode | null {
  if (!query) return node;
  const q = query.toLowerCase();
  if (node.type === "file") {
    return node.name.toLowerCase().includes(q) || node.path.toLowerCase().includes(q)
      ? node
      : null;
  }
  const matchedChildren = node.children
    .map((child) => filterTreeNode(child, query))
    .filter((child): child is TreeNode => child !== null);
  if (matchedChildren.length > 0 || node.name.toLowerCase().includes(q)) {
    return { ...node, children: matchedChildren };
  }
  return null;
}

interface TreeItemProps {
  node: TreeNode;
  depth: number;
  selectedFilePath: string | null;
  onSelectFile: (path: string) => void;
  expanded: Set<string>;
  onToggleDir: (path: string) => void;
  forceExpand: boolean;
}

function TreeItem({
  node,
  depth,
  selectedFilePath,
  onSelectFile,
  expanded,
  onToggleDir,
  forceExpand,
}: TreeItemProps) {
  const isDir = node.type === "dir";
  const isOpen = forceExpand || expanded.has(node.path) || depth === 0;
  const isSelected = !isDir && selectedFilePath === node.path;

  if (isDir) {
    return (
      <div>
        {depth > 0 && (
          <button
            type="button"
            className="tree-row"
            style={{ paddingLeft: `${(depth - 1) * 12 + 6}px` }}
            onClick={() => onToggleDir(node.path)}
          >
            {isOpen ? (
              <ChevronDown size={12} style={{ flexShrink: 0, color: "var(--text-muted)" }} />
            ) : (
              <ChevronRight size={12} style={{ flexShrink: 0, color: "var(--text-muted)" }} />
            )}
            {isOpen ? (
              <FolderOpen size={13} style={{ flexShrink: 0, color: "var(--accent-text)" }} />
            ) : (
              <Folder size={13} style={{ flexShrink: 0, color: "var(--text-muted)" }} />
            )}
            <span className="tree-row-name mono">{node.name}</span>
          </button>
        )}
        {isOpen &&
          node.children.map((child) => (
            <TreeItem
              key={child.path}
              node={child}
              depth={depth + 1}
              selectedFilePath={selectedFilePath}
              onSelectFile={onSelectFile}
              expanded={expanded}
              onToggleDir={onToggleDir}
              forceExpand={forceExpand}
            />
          ))}
      </div>
    );
  }

  return (
    <button
      type="button"
      className={`tree-row ${isSelected ? "selected" : ""}`}
      style={{ paddingLeft: `${Math.max(depth - 1, 0) * 12 + 18}px` }}
      onClick={() => onSelectFile(node.path)}
      title={`${node.path} (${node.loc} LOC, complexity ${node.complexity})`}
    >
      <span
        style={{
          width: 6,
          height: 6,
          borderRadius: "50%",
          background: languageColor(node.language),
          flexShrink: 0,
        }}
      />
      <FileCode2 size={12} style={{ flexShrink: 0, opacity: 0.7 }} />
      <span className="tree-row-name mono">{node.name}</span>
      {node.is_entry_point && (
        <Star
          size={10}
          style={{ color: "var(--emerald)", flexShrink: 0 }}
          aria-label="Entry point"
        />
      )}
      {node.loc > 0 && <span className="tree-row-meta mono">{node.loc}</span>}
    </button>
  );
}

export function Sidebar({
  activeView,
  onSelectView,
  tree,
  selectedFilePath,
  onSelectFile,
}: SidebarProps) {
  const [treeCollapsed, setTreeCollapsed] = useState(false);
  const [treeQuery, setTreeQuery] = useState("");
  const [expandedDirs, setExpandedDirs] = useState<Set<string>>(() => new Set([""]));

  const filteredTree = useMemo(() => {
    if (!tree) return null;
    return filterTreeNode(tree, treeQuery.trim());
  }, [tree, treeQuery]);

  const toggleDir = (path: string) => {
    setExpandedDirs((prev) => {
      const next = new Set(prev);
      if (next.has(path)) {
        next.delete(path);
      } else {
        next.add(path);
      }
      return next;
    });
  };

  return (
    <aside className="sidebar" aria-label="Workspace navigation">
      <nav className="sidebar-nav">
        <div className="sidebar-section-label">
          <span>Workspace</span>
        </div>
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = activeView === item.id;
          return (
            <button
              key={item.id}
              type="button"
              className={`nav-item ${active ? "active" : ""}`}
              onClick={() => onSelectView(item.id)}
              aria-current={active ? "page" : undefined}
            >
              <Icon size={15} style={{ flexShrink: 0 }} />
              <span className="nav-item-label">{item.label}</span>
              <span className="kbd">{item.shortcut}</span>
            </button>
          );
        })}
      </nav>

      <div className="sidebar-tree-section">
        <button
          type="button"
          className="tree-header"
          onClick={() => setTreeCollapsed((c) => !c)}
          style={{
            border: "none",
            background: "transparent",
            width: "100%",
            color: "var(--text-muted)",
            fontSize: 10.5,
            fontWeight: 600,
            textTransform: "uppercase",
            letterSpacing: "0.06em",
          }}
        >
          <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
            {treeCollapsed ? <ChevronRight size={12} /> : <ChevronDown size={12} />}
            Directory Tree
          </span>
        </button>

        {!treeCollapsed && (
          <>
            <div className="tree-filter-wrap">
              <input
                type="text"
                className="tree-filter-input mono"
                value={treeQuery}
                onChange={(e) => setTreeQuery(e.target.value)}
                placeholder="Filter files…"
                aria-label="Filter directory tree"
              />
            </div>

            <div className="tree-scroll">
              {!filteredTree ? (
                <div style={{ padding: "12px 10px", fontSize: 12, color: "var(--text-muted)" }}>
                  {tree ? "No matching files." : "Loading tree…"}
                </div>
              ) : (
                <TreeItem
                  node={filteredTree}
                  depth={0}
                  selectedFilePath={selectedFilePath}
                  onSelectFile={onSelectFile}
                  expanded={expandedDirs}
                  onToggleDir={toggleDir}
                  forceExpand={treeQuery.trim().length > 0}
                />
              )}
            </div>
          </>
        )}
      </div>
    </aside>
  );
}
