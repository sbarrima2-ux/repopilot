"""Deterministic Markdown, JSON, and Mermaid architecture exporters."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from repopilot.models import (
    GPSResponse,
    GraphResponse,
    HeatmapResponse,
    RadarResponse,
    RepoSummary,
)


def _mermaid_node_id(raw_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", raw_id)
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"n_{cleaned}"
    digest = hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:6]
    return f"{cleaned}_{digest}"


def _md_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()


def _mermaid_label(text: str) -> str:
    return text.replace('"', "'").replace("\n", " ").strip()


def export_mermaid(graph: GraphResponse, max_nodes: int = 45) -> str:
    """Generate a clean, valid Mermaid flowchart diagram with sanitized node IDs."""
    lines: list[str] = ["flowchart LR"]
    selected_nodes = graph.nodes[:max_nodes]
    selected_ids = {n.id for n in selected_nodes}

    # Group nodes into subgraphs by layer for visual clarity
    by_layer: dict[str, list[Any]] = {}
    for node in selected_nodes:
        by_layer.setdefault(node.layer, []).append(node)

    for layer, lnodes in by_layer.items():
        sg_id = _mermaid_node_id(f"layer_{layer}")
        lines.append(f'  subgraph {sg_id}["{_mermaid_label(layer)}"]')
        for n in lnodes:
            nid = _mermaid_node_id(n.id)
            lbl = _mermaid_label(f"{n.label} ({n.loc} LOC)")
            lines.append(f'    {nid}["{lbl}"]')
        lines.append("  end")

    for edge in graph.edges:
        if edge.source in selected_ids and edge.target in selected_ids:
            src_id = _mermaid_node_id(edge.source)
            dst_id = _mermaid_node_id(edge.target)
            arrow = "-.->" if edge.resolution == "internal_heuristic" else "-->"
            if edge.label:
                lines.append(f'  {src_id} {arrow}|"{_mermaid_label(edge.label)}"| {dst_id}')
            else:
                lines.append(f"  {src_id} {arrow} {dst_id}")

    return "\n".join(lines) + "\n"


def export_markdown(
    summary: RepoSummary,
    graph: GraphResponse,
    gps: GPSResponse,
    radar: RadarResponse,
    heatmap: HeatmapResponse,
) -> str:
    """Generate a comprehensive Markdown architecture and onboarding report."""
    lines: list[str] = [
        f"# RepoPilot Architecture Report — {summary.name}",
        "",
        f"- **Source**: `{summary.source}` ({summary.source_type})",
        f"- **Analyzed At**: `{summary.analyzed_at}` ({summary.analysis_time_ms:.1f} ms)",
        f"- **Branch / Commit**: `{summary.branch or 'n/a'}` / `{(summary.commit_sha or 'n/a')[:12]}`",
        "",
        "## Repository Overview",
        "",
        "| Metric | Value |",
        "| :--- | ---: |",
        f"| Total Files | {summary.total_files} |",
        f"| Analyzed Code Files | {summary.analyzed_code_files} |",
        f"| Total Lines of Code | {summary.total_loc:,} |",
        f"| Extracted Symbols | {summary.total_symbols:,} |",
        f"| Internal Dependencies | {summary.total_internal_edges:,} |",
        f"| External Dependencies | {summary.total_external_deps:,} |",
        f"| Circular Dependencies | {len(summary.circular_dependencies)} |",
        f"| Documentation Health Score | {summary.doc_health.score}/100 |",
        "",
    ]

    if summary.languages:
        lines.extend(
            [
                "## Language Breakdown",
                "",
                "| Language | Files | LOC | Share | Tier |",
                "| :--- | ---: | ---: | ---: | :--- |",
            ]
        )
        for lang in summary.languages[:12]:
            lines.append(
                f"| {lang.language} | {lang.files} | {lang.loc:,} | {lang.percentage:.1f}% | `{lang.tier}` |"
            )
        lines.append("")

    if summary.frameworks:
        lines.extend(["## Detected Frameworks & Tooling", ""])
        for fw in summary.frameworks:
            ev = ", ".join(f"`{e}`" for e in fw.evidence[:3])
            lines.append(f"- **{fw.name}** ({fw.category}) — evidence: {ev}")
        lines.append("")

    lines.extend(
        [
            "## Architecture Dependency Diagram",
            "",
            "```mermaid",
            export_mermaid(graph).rstrip(),
            "```",
            "",
        ]
    )

    if gps.route:
        lines.extend(["## Codebase GPS — Recommended Reading Route", ""])
        for cp in gps.route:
            syms = ", ".join(f"`{s}`" for s in cp.focus_symbols[:4]) or "module overview"
            lines.append(
                f"{cp.step}. **{cp.title}** (`{cp.file_path}:{cp.start_line}-{cp.end_line}`)"
            )
            lines.append(f"   - *Why read*: {cp.why_read}")
            lines.append(f"   - *Focus symbols*: {syms}")
        lines.append("")

    if radar.opportunities:
        lines.extend(
            [
                "## Contribution Radar (Top Opportunities)",
                "",
                "| Difficulty | Category | Opportunity | Location | Analysis Type |",
                "| :--- | :--- | :--- | :--- | :--- |",
            ]
        )
        for opp in radar.opportunities[:15]:
            loc = f"`{opp.file_path}:{opp.line}`" if opp.file_path else (opp.url or "-")
            lines.append(
                f"| `{opp.difficulty}` | `{opp.category}` | {_md_cell(opp.title)} | {_md_cell(loc)} | `{opp.analysis_type}` |"
            )
        lines.append("")

    if heatmap.files:
        lines.extend(
            [
                "## Complexity Hotspots",
                "",
                "| File | Layer | LOC | Complexity | Max Fn Complexity | Fan-In | Risk |",
                "| :--- | :--- | ---: | ---: | ---: | ---: | :--- |",
            ]
        )
        for hf in heatmap.files[:12]:
            lines.append(
                f"| `{hf.path}` | {hf.layer} | {hf.loc} | {hf.complexity} | {hf.max_symbol_complexity} | {hf.fan_in} | `{hf.risk_level}` |"
            )
        lines.append("")

    if summary.circular_dependencies:
        lines.extend(["## Circular Dependencies", ""])
        for cyc in summary.circular_dependencies[:10]:
            lines.append(f"- {' -> '.join(f'`{p}`' for p in cyc)} -> `{cyc[0]}`")
        lines.append("")

    return "\n".join(lines)


def export_json(
    summary: RepoSummary,
    graph: GraphResponse,
    gps: GPSResponse,
    radar: RadarResponse,
    heatmap: HeatmapResponse,
) -> str:
    """Serialize full analysis report as formatted JSON."""
    payload = {
        "summary": summary.model_dump(),
        "graph": graph.model_dump(),
        "gps": gps.model_dump(),
        "radar": radar.model_dump(),
        "heatmap": heatmap.model_dump(),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)
