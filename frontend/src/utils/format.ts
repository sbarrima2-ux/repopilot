import type { TreeNode } from "../types/repopilot";

export type ViewId =
  | "overview"
  | "architecture"
  | "gps"
  | "radar"
  | "impact"
  | "heatmap"
  | "search";

export function formatNumber(n: number | undefined | null): string {
  if (n === undefined || n === null || Number.isNaN(n)) return "0";
  return n.toLocaleString();
}

export function formatDuration(ms: number | undefined | null): string {
  if (!ms || ms < 1) return "<1 ms";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

export function formatDateShort(iso: string | undefined | null): string {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
    return d.toLocaleDateString(undefined, {
      month: "short",
      day: "numeric",
      year: "numeric",
    });
  } catch {
    return iso.slice(0, 10);
  }
}

const LANG_COLORS: Record<string, string> = {
  python: "#3b82f6",
  typescript: "#38bdf8",
  tsx: "#38bdf8",
  javascript: "#f59e0b",
  jsx: "#f59e0b",
  go: "#06b6d4",
  rust: "#f97316",
  java: "#ef4444",
  "c++": "#8b5cf6",
  cpp: "#8b5cf6",
  c: "#64748b",
  csharp: "#10b981",
  "c#": "#10b981",
  ruby: "#e11d48",
  php: "#818cf8",
  css: "#60a5fa",
  html: "#f97316",
  json: "#94a3b8",
  yaml: "#a78bfa",
  toml: "#94a3b8",
  markdown: "#64748b",
  shell: "#10b981",
  sql: "#14b8a6",
};

export function languageColor(lang?: string | null): string {
  if (!lang) return "#64748b";
  return LANG_COLORS[lang.toLowerCase()] ?? "#64748b";
}

export function flattenTreeFiles(node: TreeNode | null): TreeNode[] {
  if (!node) return [];
  const result: TreeNode[] = [];
  const walk = (n: TreeNode) => {
    if (n.type === "file") {
      result.push(n);
    } else if (n.children) {
      for (const child of n.children) {
        walk(child);
      }
    }
  };
  walk(node);
  return result;
}
