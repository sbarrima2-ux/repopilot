"""NetworkX dependency graph construction, architectural layering, cycle detection, and layout."""

from __future__ import annotations

import itertools
import json
import math
import tomllib
from collections import Counter, defaultdict
from pathlib import PurePosixPath
from typing import Literal

import networkx as nx

from repopilot.models import (
    FileRecord,
    GraphEdge,
    GraphNode,
    GraphResponse,
    HeatmapFile,
    HeatmapFunction,
    HeatmapResponse,
)

LAYER_ORDER: tuple[str, ...] = (
    "Entry Point",
    "UI / Components",
    "API / Routes",
    "Core / Services",
    "Data / Models",
    "Config",
    "Tests",
    "Docs",
)

_ENTRY_BASENAMES: frozenset[str] = frozenset(
    {
        "main.py",
        "__main__.py",
        "app.py",
        "cli.py",
        "server.py",
        "manage.py",
        "wsgi.py",
        "asgi.py",
        "main.ts",
        "main.tsx",
        "main.js",
        "main.jsx",
        "index.tsx",
        "app.tsx",
        "server.ts",
        "server.js",
        "cli.ts",
        "cli.js",
        "main.go",
        "main.rs",
        "main.c",
        "main.cpp",
    }
)


def _extract_manifest_entry_hints(file_contents: dict[str, str]) -> set[str]:
    """Extract likely entry-point file stems/paths from package.json and pyproject.toml."""
    hints: set[str] = set()
    for path, text in file_contents.items():
        name = PurePosixPath(path).name.lower()
        parent = str(PurePosixPath(path).parent)
        parent_prefix = "" if parent == "." else parent + "/"

        if name == "package.json":
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict):
                for key in ("main", "module"):
                    val = data.get(key)
                    if isinstance(val, str) and val.strip():
                        hints.add((parent_prefix + val.lstrip("./")).lower())
                bin_field = data.get("bin")
                if isinstance(bin_field, str):
                    hints.add((parent_prefix + bin_field.lstrip("./")).lower())
                elif isinstance(bin_field, dict):
                    for v in bin_field.values():
                        if isinstance(v, str):
                            hints.add((parent_prefix + v.lstrip("./")).lower())

        elif name == "pyproject.toml":
            try:
                data = tomllib.loads(text)
            except Exception:
                continue
            scripts = data.get("project", {}).get("scripts", {}) if isinstance(data.get("project"), dict) else {}
            if isinstance(scripts, dict):
                for target in scripts.values():
                    if isinstance(target, str) and ":" in target:
                        mod_path = target.split(":", 1)[0].replace(".", "/") + ".py"
                        hints.add(mod_path.lower())
                        hints.add((parent_prefix + mod_path).lower())
    return hints


def detect_entry_point(
    rec: FileRecord,
    content: str,
    has_main_guard: bool,
    manifest_hints: set[str],
) -> bool:
    """Determine whether a file is an application/CLI/UI entry point."""
    if rec.is_test or rec.is_doc or rec.is_config:
        return False
    if rec.tier not in ("tier1_ast", "tier2_structural"):
        return False

    path_lower = rec.path.lower()
    name_lower = rec.name.lower()

    if path_lower in manifest_hints or any(path_lower.endswith("/" + h) for h in manifest_hints):
        return True
    if has_main_guard:
        return True
    if name_lower in _ENTRY_BASENAMES:
        return True
    if "FastAPI(" in content or "createRoot(" in content or "ReactDOM.render(" in content:
        return True
    if "express()" in content and ".listen(" in content:
        return True
    if "Flask(" in content and ("__name__" in content or ".run(" in content):
        return True
    return False


def assign_layer(rec: FileRecord) -> str:
    """Classify a file into a deterministic architectural layer."""
    if rec.is_test:
        return "Tests"
    if rec.is_doc:
        return "Docs"
    if rec.is_config:
        return "Config"
    if rec.is_entry_point:
        return "Entry Point"

    parts = [p.lower() for p in PurePosixPath(rec.path).parts]
    stem = PurePosixPath(rec.path).stem.lower()
    joined = "/".join(parts)

    if any(k in parts[:-1] for k in ("api", "routes", "router", "routers", "endpoints", "controllers", "handlers", "graphql")):
        return "API / Routes"
    if any(k in stem for k in ("route", "router", "controller", "endpoint", "handler", "api")):
        return "API / Routes"

    if any(k in parts[:-1] for k in ("components", "views", "pages", "ui", "screens", "widgets", "layouts", "styles")):
        return "UI / Components"
    if rec.path.endswith((".tsx", ".jsx", ".css", ".scss", ".html")) or any(
        s.kind == "component" for s in rec.symbols
    ):
        return "UI / Components"

    if any(k in parts[:-1] for k in ("models", "schemas", "schema", "entities", "db", "database", "storage", "repositories", "migrations", "types")):
        return "Data / Models"
    if any(k in stem for k in ("model", "schema", "storage", "database", "entity", "repository", "types", "store")):
        return "Data / Models"

    if "config" in stem or "settings" in stem or "constants" in stem:
        return "Config"

    if "docs" in joined:
        return "Docs"

    return "Core / Services"


def assign_cluster(rel_path: str) -> str:
    """Assign a clean directory-based cluster name for a file."""
    parts = PurePosixPath(rel_path).parts
    if len(parts) <= 1:
        return "root"
    dir_parts = parts[:-1]
    wrapper_roots = {"src", "backend", "frontend", "packages", "apps", "lib", "app"}
    if dir_parts[0].lower() in wrapper_roots and len(dir_parts) >= 2:
        if len(dir_parts) >= 3 and dir_parts[1].lower() in {"src", "repopilot"}:
            return f"{dir_parts[1]}/{dir_parts[2]}"
        return f"{dir_parts[0]}/{dir_parts[1]}"
    if len(dir_parts) >= 2:
        return f"{dir_parts[0]}/{dir_parts[1]}"
    return dir_parts[0]


def enrich_files_and_build_graph(
    files: list[FileRecord],
    file_contents: dict[str, str],
    main_guards: dict[str, bool],
    max_cycles: int = 20,
) -> tuple[nx.DiGraph, list[list[str]]]:
    """Mutate FileRecord metrics (layer, cluster, entry_point, fan_in/out, centrality) and return (DiGraph, cycles)."""
    manifest_hints = _extract_manifest_entry_hints(file_contents)
    file_map = {f.path: f for f in files}

    for rec in files:
        content = file_contents.get(rec.path, "")
        rec.is_entry_point = detect_entry_point(
            rec, content, main_guards.get(rec.path, False), manifest_hints
        )
        rec.layer = assign_layer(rec)
        rec.cluster = assign_cluster(rec.path)

    graph = nx.DiGraph()
    for rec in files:
        if rec.tier in ("tier1_ast", "tier2_structural") or rec.is_entry_point:
            graph.add_node(rec.path)

    for rec in files:
        for edge in rec.imports:
            if (
                edge.resolution in ("internal_verified", "internal_heuristic")
                and edge.target_file
                and edge.target_file in file_map
                and edge.target_file != rec.path
            ):
                if rec.path not in graph:
                    graph.add_node(rec.path)
                if edge.target_file not in graph:
                    graph.add_node(edge.target_file)

                if graph.has_edge(rec.path, edge.target_file):
                    data = graph[rec.path][edge.target_file]
                    data["weight"] += 1
                    data["confidence"] = max(data["confidence"], edge.confidence)
                    if edge.resolution == "internal_verified":
                        data["resolution"] = "internal_verified"
                        data["analysis_type"] = "verified_static"
                    names = data["imported_names"]
                    for nm in edge.imported_names:
                        if nm not in names and len(names) < 12:
                            names.append(nm)
                else:
                    graph.add_edge(
                        rec.path,
                        edge.target_file,
                        weight=1,
                        resolution=edge.resolution,
                        analysis_type=edge.analysis_type,
                        confidence=edge.confidence,
                        imported_names=list(edge.imported_names[:12]),
                    )

    # Centrality & fan-in / fan-out
    pagerank: dict[str, float] = {}
    if graph.number_of_nodes() > 0:
        try:
            pagerank = nx.pagerank(graph, alpha=0.85, max_iter=100)
        except Exception:
            n = graph.number_of_nodes()
            pagerank = {node: 1.0 / n for node in graph.nodes}

    for rec in files:
        if rec.path in graph:
            rec.fan_in = int(graph.in_degree(rec.path))
            rec.fan_out = int(graph.out_degree(rec.path))
            rec.centrality = round(float(pagerank.get(rec.path, 0.0)), 6)
        else:
            rec.fan_in = 0
            rec.fan_out = 0
            rec.centrality = 0.0

    # Bounded circular dependency detection via nontrivial SCCs
    cycles: list[list[str]] = []
    if graph.number_of_edges() > 0:
        for scc in nx.strongly_connected_components(graph):
            if len(scc) <= 1:
                continue
            sub = graph.subgraph(scc)
            remaining = max_cycles - len(cycles)
            if remaining <= 0:
                break
            for cyc in itertools.islice(nx.simple_cycles(sub), remaining):
                cycles.append(list(cyc))
            if len(cycles) >= max_cycles:
                break

    return graph, cycles


def _compute_layered_positions(nodes: list[GraphNode]) -> None:
    """Assign clean deterministic left-to-right coordinates grouped by architectural layer."""
    layer_rank = {layer: idx for idx, layer in enumerate(LAYER_ORDER)}
    grouped: dict[str, list[GraphNode]] = defaultdict(list)
    for node in nodes:
        grouped[node.layer].append(node)

    active_layers = sorted(grouped.keys(), key=lambda l: (layer_rank.get(l, 99), l))
    col_x = 0.0
    col_gap = 310.0
    row_gap = 128.0
    max_per_subcol = 9

    for layer in active_layers:
        layer_nodes = sorted(
            grouped[layer],
            key=lambda n: (-n.fan_in - n.fan_out, -int(n.is_entry_point), n.path),
        )
        subcols = max(1, math.ceil(len(layer_nodes) / max_per_subcol))
        for idx, node in enumerate(layer_nodes):
            sc = idx // max_per_subcol
            row = idx % max_per_subcol
            node.x = round(col_x + sc * 260.0, 1)
            node.y = round(row * row_gap + (sc % 2) * 32.0, 1)
        col_x += subcols * col_gap


def build_graph_response(
    repo_id: str,
    files: list[FileRecord],
    cycles: list[list[str]],
    mode: Literal["files", "clusters"] = "files",
    cluster_filter: str | None = None,
    language_filter: str | None = None,
    layer_filter: str | None = None,
    search_filter: str | None = None,
    hide_tests: bool = False,
    limit: int = 250,
) -> GraphResponse:
    """Build a filtered, deterministically laid-out GraphResponse for React Flow."""
    code_files = [
        f
        for f in files
        if f.tier in ("tier1_ast", "tier2_structural") or f.fan_in > 0 or f.fan_out > 0 or f.is_entry_point
    ]
    all_clusters = sorted({f.cluster for f in code_files})
    all_layers = sorted(
        {f.layer for f in code_files},
        key=lambda l: (LAYER_ORDER.index(l) if l in LAYER_ORDER else 99, l),
    )

    # Precompute cycle edge pairs for highlighting
    cycle_pairs: set[tuple[str, str]] = set()
    for cyc in cycles:
        if len(cyc) >= 2:
            for i in range(len(cyc)):
                cycle_pairs.add((cyc[i], cyc[(i + 1) % len(cyc)]))

    filtered = code_files
    if hide_tests:
        filtered = [f for f in filtered if not f.is_test]
    if cluster_filter:
        filtered = [f for f in filtered if f.cluster == cluster_filter]
    if layer_filter:
        layer_low = layer_filter.lower()
        filtered = [f for f in filtered if f.layer.lower() == layer_low]
    if language_filter:
        lang_low = language_filter.lower()
        filtered = [f for f in filtered if f.language.lower() == lang_low]
    if search_filter:
        q = search_filter.strip().lower()
        filtered = [
            f
            for f in filtered
            if q in f.path.lower() or q in f.name.lower() or any(q in s.name.lower() for s in f.symbols)
        ]

    if mode == "clusters":
        return _build_cluster_graph_response(
            repo_id=repo_id,
            files=filtered,
            all_clusters=all_clusters,
            all_layers=all_layers,
            cycles=cycles,
            limit=limit,
        )

    total_nodes = len(filtered)
    # Prioritize entry points, high-centrality/high-degree connectors, then complexity
    ranked = sorted(
        filtered,
        key=lambda f: (
            -int(f.is_entry_point),
            -(f.fan_in + f.fan_out),
            -f.complexity,
            f.path,
        ),
    )
    truncated = total_nodes > limit
    selected = ranked[:limit]
    selected_paths = {f.path for f in selected}

    nodes: list[GraphNode] = []
    for rec in selected:
        analysis_t = "tier2_structural" if rec.tier == "tier2_structural" else "verified_static"
        nodes.append(
            GraphNode(
                id=rec.path,
                label=rec.name,
                node_type="file",
                path=rec.path,
                language=rec.language,
                layer=rec.layer,
                cluster=rec.cluster,
                loc=rec.loc,
                complexity=rec.complexity,
                symbol_count=rec.symbol_count,
                fan_in=rec.fan_in,
                fan_out=rec.fan_out,
                is_entry_point=rec.is_entry_point,
                is_test=rec.is_test,
                file_count=1,
                analysis_type=analysis_t,
            )
        )

    _compute_layered_positions(nodes)

    edge_map: dict[tuple[str, str], GraphEdge] = {}
    for rec in selected:
        for imp in rec.imports:
            if (
                imp.resolution in ("internal_verified", "internal_heuristic")
                and imp.target_file
                and imp.target_file in selected_paths
                and imp.target_file != rec.path
            ):
                key = (rec.path, imp.target_file)
                if key in edge_map:
                    existing = edge_map[key]
                    existing.weight += 1
                    existing.confidence = max(existing.confidence, imp.confidence)
                    if imp.resolution == "internal_verified":
                        existing.resolution = "internal_verified"
                        existing.analysis_type = "verified_static"
                else:
                    label = ", ".join(imp.imported_names[:2])
                    if len(imp.imported_names) > 2:
                        label += f" +{len(imp.imported_names) - 2}"
                    edge_map[key] = GraphEdge(
                        id=f"{rec.path}->{imp.target_file}",
                        source=rec.path,
                        target=imp.target_file,
                        label=label,
                        weight=1,
                        resolution=imp.resolution,
                        analysis_type=imp.analysis_type,
                        confidence=imp.confidence,
                        is_cycle=key in cycle_pairs,
                    )

    edges = sorted(edge_map.values(), key=lambda e: (e.source, e.target))
    return GraphResponse(
        repo_id=repo_id,
        mode="files",
        total_nodes=total_nodes,
        returned_nodes=len(nodes),
        truncated=truncated,
        clusters=all_clusters,
        layers=all_layers,
        nodes=nodes,
        edges=edges,
        cycles=cycles,
    )


def _build_cluster_graph_response(
    repo_id: str,
    files: list[FileRecord],
    all_clusters: list[str],
    all_layers: list[str],
    cycles: list[list[str]],
    limit: int,
) -> GraphResponse:
    by_cluster: dict[str, list[FileRecord]] = defaultdict(list)
    file_to_cluster: dict[str, str] = {}
    for f in files:
        by_cluster[f.cluster].append(f)
        file_to_cluster[f.path] = f.cluster

    cluster_edges_weight: Counter[tuple[str, str]] = Counter()
    for f in files:
        src_c = f.cluster
        for imp in f.imports:
            if (
                imp.resolution in ("internal_verified", "internal_heuristic")
                and imp.target_file
                and imp.target_file in file_to_cluster
            ):
                dst_c = file_to_cluster[imp.target_file]
                if dst_c != src_c:
                    cluster_edges_weight[(src_c, dst_c)] += 1

    in_deg: Counter[str] = Counter()
    out_deg: Counter[str] = Counter()
    for (s, t) in cluster_edges_weight:
        out_deg[s] += 1
        in_deg[t] += 1

    cluster_nodes: list[GraphNode] = []
    for cname, cfiles in sorted(by_cluster.items()):
        lang_counts = Counter(f.language for f in cfiles)
        layer_counts = Counter(f.layer for f in cfiles)
        dominant_lang = lang_counts.most_common(1)[0][0] if lang_counts else "Mixed"
        dominant_layer = layer_counts.most_common(1)[0][0] if layer_counts else "Core / Services"
        cluster_nodes.append(
            GraphNode(
                id=f"cluster::{cname}",
                label=cname,
                node_type="cluster",
                path=cname,
                language=dominant_lang,
                layer=dominant_layer,
                cluster=cname,
                loc=sum(f.loc for f in cfiles),
                complexity=sum(f.complexity for f in cfiles),
                symbol_count=sum(f.symbol_count for f in cfiles),
                fan_in=in_deg[cname],
                fan_out=out_deg[cname],
                is_entry_point=any(f.is_entry_point for f in cfiles),
                is_test=all(f.is_test for f in cfiles),
                file_count=len(cfiles),
                analysis_type="verified_static",
            )
        )

    total_nodes = len(cluster_nodes)
    truncated = total_nodes > limit
    cluster_nodes = sorted(
        cluster_nodes, key=lambda n: (-n.file_count, -(n.fan_in + n.fan_out), n.label)
    )[:limit]
    kept = {n.cluster for n in cluster_nodes}
    _compute_layered_positions(cluster_nodes)

    edges: list[GraphEdge] = []
    for (src_c, dst_c), w in sorted(cluster_edges_weight.items()):
        if src_c in kept and dst_c in kept:
            is_cyc = (dst_c, src_c) in cluster_edges_weight
            edges.append(
                GraphEdge(
                    id=f"cluster::{src_c}->cluster::{dst_c}",
                    source=f"cluster::{src_c}",
                    target=f"cluster::{dst_c}",
                    label=f"{w} imports",
                    weight=w,
                    resolution="cluster_aggregate",
                    analysis_type="verified_static",
                    confidence=1.0,
                    is_cycle=is_cyc,
                )
            )

    return GraphResponse(
        repo_id=repo_id,
        mode="clusters",
        total_nodes=total_nodes,
        returned_nodes=len(cluster_nodes),
        truncated=truncated,
        clusters=all_clusters,
        layers=all_layers,
        nodes=cluster_nodes,
        edges=edges,
        cycles=cycles,
    )


def build_heatmap_response(repo_id: str, files: list[FileRecord]) -> HeatmapResponse:
    """Compute file and function complexity hotspots and coupling risk levels."""
    code_files = [f for f in files if f.tier in ("tier1_ast", "tier2_structural") and f.loc > 0]
    heatmap_files: list[HeatmapFile] = []
    all_functions: list[HeatmapFunction] = []

    for rec in code_files:
        coupling = rec.fan_in * 1.6 + rec.fan_out * 0.7
        score = round(
            (rec.complexity * 1.4) + (rec.max_symbol_complexity * 2.5) + (coupling * 2.0) + (rec.loc / 60.0),
            2,
        )
        if rec.max_symbol_complexity >= 15 or score >= 65:
            risk: Literal["low", "moderate", "high", "critical"] = "critical"
        elif rec.max_symbol_complexity >= 10 or score >= 38:
            risk = "high"
        elif rec.max_symbol_complexity >= 6 or score >= 18:
            risk = "moderate"
        else:
            risk = "low"

        heatmap_files.append(
            HeatmapFile(
                path=rec.path,
                language=rec.language,
                layer=rec.layer,
                cluster=rec.cluster,
                loc=rec.loc,
                complexity=rec.complexity,
                max_symbol_complexity=rec.max_symbol_complexity,
                fan_in=rec.fan_in,
                fan_out=rec.fan_out,
                hotspot_score=score,
                risk_level=risk,
            )
        )

        for sym in rec.symbols:
            if sym.kind in ("function", "async_function", "method", "component"):
                sym_loc = max(1, sym.end_line - sym.start_line + 1)
                all_functions.append(
                    HeatmapFunction(
                        id=sym.id,
                        name=f"{sym.parent}.{sym.name}" if sym.parent else sym.name,
                        kind=sym.kind,
                        file_path=rec.path,
                        start_line=sym.start_line,
                        end_line=sym.end_line,
                        complexity=sym.complexity,
                        loc=sym_loc,
                        has_docstring=sym.has_docstring,
                    )
                )

    heatmap_files.sort(key=lambda h: (-h.hotspot_score, -h.complexity, h.path))
    all_functions.sort(key=lambda fn: (-fn.complexity, -fn.loc, fn.file_path))

    max_comp = max((h.complexity for h in heatmap_files), default=0)
    avg_comp = (
        round(sum(h.complexity for h in heatmap_files) / len(heatmap_files), 2)
        if heatmap_files
        else 0.0
    )

    return HeatmapResponse(
        repo_id=repo_id,
        files=heatmap_files[:200],
        top_functions=all_functions[:60],
        max_complexity=max_comp,
        avg_complexity=avg_comp,
    )
