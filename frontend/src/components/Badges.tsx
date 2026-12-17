import { CheckCircle2, CircleDot, GitPullRequest, Layers, Sparkles } from "lucide-react";
import type { AnalysisType, ConfidenceTier, DifficultyLevel } from "../types/repopilot";

export function AnalysisTypeBadge({ type }: { type: AnalysisType }) {
  switch (type) {
    case "verified_static":
      return (
        <span className="badge badge-emerald" title="Derived directly from static AST / import resolution">
          <CheckCircle2 size={11} />
          Verified Static
        </span>
      );
    case "heuristic":
      return (
        <span className="badge badge-amber" title="Estimated using deterministic heuristic rules">
          <Sparkles size={11} />
          Heuristic
        </span>
      );
    case "github_issue":
      return (
        <span className="badge badge-sky" title="Fetched directly from GitHub Issues">
          <GitPullRequest size={11} />
          GitHub Issue
        </span>
      );
    case "tier2_structural":
      return (
        <span className="badge badge-violet" title="Structural Tier-2 language extraction">
          <Layers size={11} />
          Tier-2 Structural
        </span>
      );
    default:
      return <span className="badge">{type}</span>;
  }
}

export function ConfidenceBadge({
  tier,
  confidence,
}: {
  tier: ConfidenceTier;
  confidence?: number;
}) {
  const pct =
    confidence !== undefined ? ` ${Math.round(confidence <= 1 ? confidence * 100 : confidence)}%` : "";
  const cls =
    tier === "high"
      ? "badge-emerald"
      : tier === "medium"
        ? "badge-amber"
        : "badge-rose";
  const label = tier === "high" ? "High" : tier === "medium" ? "Medium" : "Uncertain";

  return (
    <span className={`badge ${cls}`}>
      <CircleDot size={10} />
      {label}
      {pct}
    </span>
  );
}

export function DifficultyBadge({ level }: { level: DifficultyLevel }) {
  const cls =
    level === "starter"
      ? "badge-emerald"
      : level === "intermediate"
        ? "badge-amber"
        : "badge-rose";
  const label = level.charAt(0).toUpperCase() + level.slice(1);
  return <span className={`badge ${cls}`}>{label}</span>;
}

export function LayerBadge({ layer }: { layer: string }) {
  return <span className="badge badge-layer mono">{layer || "other"}</span>;
}

export function RiskBadge({ level }: { level: "low" | "moderate" | "high" | "critical" }) {
  const cls =
    level === "low"
      ? "badge-emerald"
      : level === "moderate"
        ? "badge-amber"
        : "badge-rose";
  const label = level.charAt(0).toUpperCase() + level.slice(1);
  return <span className={`badge ${cls}`}>{label}</span>;
}
