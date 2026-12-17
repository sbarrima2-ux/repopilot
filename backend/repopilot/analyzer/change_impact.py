"""Change Impact blast-radius analyzer (reverse BFS with confidence decay) and safe Git commit diff."""

from __future__ import annotations

import hashlib
import tempfile
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Callable, Literal

from repopilot.models import (
    AnalysisType,
    CommitInfo,
    CompareResponse,
    ConfidenceTier,
    FileRecord,
    GraphEdge,
    GraphNode,
    ImpactedItem,
    ImpactResponse,
)
from repopilot.security import (
    SecurityValidationError,
    safe_extract_tarball,
    safe_git_archive_bytes,
    safe_git_command,
    validate_git_ref,
)


def _confidence_tier(score: float) -> ConfidenceTier:
    if score >= 0.8:
        return "high"
    if score >= 0.5:
        return "medium"
    return "uncertain"


def compute_change_impact(
    repo_id: str,
    files: list[FileRecord],
    cycles: list[list[str]],
    target_type: Literal["file", "symbol"],
    target_id: str,
    max_depth: int = 4,
) -> ImpactResponse:
    """Run reverse BFS over internal dependencies to compute Change Impact blast radius."""
    max_depth = max(1, min(max_depth, 8))
    file_map: dict[str, FileRecord] = {f.path: f for f in files}

    target_file = target_id
    target_symbol_name: str | None = None
    target_label = target_id

    if target_type == "symbol":
        # Match by exact SymbolInfo.id or by file_path::symbol_name
        matched_sym = None
        for rec in files:
            for sym in rec.symbols:
                qual = f"{sym.parent}.{sym.name}" if sym.parent else sym.name
                if sym.id == target_id or f"{rec.path}::{qual}" == target_id or f"{rec.path}::{sym.name}" == target_id:
                    matched_sym = sym
                    target_file = rec.path
                    target_symbol_name = sym.name
                    target_label = f"{qual} ({rec.name})"
                    break
            if matched_sym is not None:
                break
        if matched_sym is None:
            if "::" in target_id:
                cand_file, cand_sym = target_id.split("::", 1)
                cand_sym = cand_sym.split("@", 1)[0].split(".")[-1]
                if cand_file in file_map:
                    target_file = cand_file
                    target_symbol_name = cand_sym
                    target_label = f"{cand_sym} ({file_map[cand_file].name})"
                else:
                    raise KeyError(f"Symbol target not found: {target_id}")
            else:
                raise KeyError(f"Symbol target not found: {target_id}")
    else:
        if target_file not in file_map:
            raise KeyError(f"File target not found: {target_id}")
        target_label = file_map[target_file].name

    # Build reverse adjacency: target -> list of (dependent_file, edge_confidence, analysis_type, resolution, imported_names)
    rev_adj: dict[str, list[tuple[str, float, AnalysisType, str, list[str]]]] = defaultdict(list)
    for rec in files:
        best_by_target: dict[str, tuple[float, AnalysisType, str, list[str]]] = {}
        for imp in rec.imports:
            if (
                imp.resolution in ("internal_verified", "internal_heuristic")
                and imp.target_file
                and imp.target_file in file_map
                and imp.target_file != rec.path
            ):
                prev = best_by_target.get(imp.target_file)
                if prev is None:
                    best_by_target[imp.target_file] = (
                        imp.confidence,
                        imp.analysis_type,
                        imp.resolution,
                        list(imp.imported_names),
                    )
                else:
                    merged_names = list(dict.fromkeys([*prev[3], *imp.imported_names]))
                    best_conf = max(prev[0], imp.confidence)
                    best_res = "internal_verified" if "internal_verified" in (prev[2], imp.resolution) else imp.resolution
                    if "verified_static" in (prev[1], imp.analysis_type) and best_res == "internal_verified":
                        best_at: AnalysisType = "verified_static"
                    elif "tier2_structural" in (prev[1], imp.analysis_type):
                        best_at = "tier2_structural"
                    else:
                        best_at = "heuristic"
                    best_by_target[imp.target_file] = (best_conf, best_at, best_res, merged_names)
        for tgt, (conf, atype, res, names) in best_by_target.items():
            rev_adj[tgt].append((rec.path, conf, atype, res, names))

    # Helper to check whether dependent explicitly references target_symbol_name
    def _dep_references_symbol(dep_path: str, imported_names: list[str], sym_name: str) -> bool:
        if sym_name in imported_names or "*" in imported_names:
            return True
        dep_rec = file_map.get(dep_path)
        if dep_rec is None:
            return False
        for sym in dep_rec.symbols:
            for call in sym.calls:
                if call == sym_name or call.endswith(f".{sym_name}"):
                    return True
        return False

    # Reverse BFS tracking best (shortest depth, highest confidence) and dependency paths
    best_depth: dict[str, int] = {target_file: 0}
    best_conf: dict[str, float] = {target_file: 1.0}
    best_atype: dict[str, AnalysisType] = {target_file: "verified_static"}
    paths_map: dict[str, list[list[str]]] = {target_file: [[target_file]]}
    subgraph_edge_pairs: dict[tuple[str, str], tuple[float, AnalysisType, str]] = {}

    queue: deque[tuple[str, int]] = deque([(target_file, 0)])

    while queue:
        current, depth = queue.popleft()
        if depth >= max_depth:
            continue
        cur_conf = best_conf[current]
        cur_atype = best_atype[current]

        for dep_file, edge_conf, edge_atype, edge_res, imported_names in rev_adj.get(current, []):
            next_depth = depth + 1
            effective_edge_conf = edge_conf
            effective_atype: AnalysisType = edge_atype

            if depth == 0 and target_type == "symbol" and target_symbol_name:
                if _dep_references_symbol(dep_file, imported_names, target_symbol_name):
                    effective_edge_conf = min(edge_conf, 0.95)
                else:
                    effective_edge_conf = min(edge_conf, 0.70)
                    effective_atype = "heuristic"

            # Attenuate confidence by 0.82 per additional hop (0.82 ** (depth - 1) on uniform chains)
            if depth == 0:
                step_conf = round(effective_edge_conf, 4)
            else:
                step_conf = round(cur_conf * effective_edge_conf * 0.82, 4)

            # Propagate heuristic / tier2 taint honestly across hops
            if cur_atype == "heuristic" or effective_atype == "heuristic":
                effective_atype = "heuristic"
            elif cur_atype == "tier2_structural" or effective_atype == "tier2_structural":
                effective_atype = "tier2_structural"
            elif next_depth > 1 and step_conf < 0.75:
                effective_atype = "heuristic"

            # Record edge in subgraph direction: dep_file imports current (source=dep_file, target=current)
            edge_key = (dep_file, current)
            if edge_key not in subgraph_edge_pairs or step_conf > subgraph_edge_pairs[edge_key][0]:
                subgraph_edge_pairs[edge_key] = (effective_edge_conf, effective_atype, edge_res)

            prev_depth = best_depth.get(dep_file)
            if prev_depth is None:
                best_depth[dep_file] = next_depth
                best_conf[dep_file] = step_conf
                best_atype[dep_file] = effective_atype
                paths_map[dep_file] = [p + [dep_file] for p in paths_map[current][:3]]
                queue.append((dep_file, next_depth))
            elif prev_depth == next_depth:
                if step_conf > best_conf[dep_file]:
                    best_conf[dep_file] = step_conf
                    best_atype[dep_file] = effective_atype
                for p in paths_map[current][:2]:
                    cand_p = p + [dep_file]
                    if cand_p not in paths_map[dep_file] and len(paths_map[dep_file]) < 4:
                        paths_map[dep_file].append(cand_p)

    impacted_items: list[ImpactedItem] = []
    for path, depth in best_depth.items():
        if path == target_file:
            continue
        rec = file_map[path]
        conf = round(best_conf[path], 3)
        impacted_items.append(
            ImpactedItem(
                file_path=path,
                layer=rec.layer,
                language=rec.language,
                depth=depth,
                relationship="direct" if depth == 1 else "indirect",
                confidence=conf,
                confidence_tier=_confidence_tier(conf),
                analysis_type=best_atype[path],
                paths=paths_map.get(path, []),
                is_test=rec.is_test,
                is_entry_point=rec.is_entry_point,
            )
        )

    impacted_items.sort(key=lambda i: (i.depth, -i.confidence, i.file_path))

    direct_count = sum(1 for i in impacted_items if i.relationship == "direct")
    indirect_count = sum(1 for i in impacted_items if i.relationship == "indirect")
    total_impacted = len(impacted_items)
    affected_tests = sorted(i.file_path for i in impacted_items if i.is_test)
    target_rec = file_map[target_file]
    touches_entry_point = target_rec.is_entry_point or any(i.is_entry_point for i in impacted_items)
    in_cycle = any(target_file in cyc for cyc in cycles)

    if total_impacted >= 15 or (touches_entry_point and total_impacted >= 8) or (in_cycle and total_impacted >= 5):
        risk: Literal["low", "moderate", "high", "critical"] = "critical"
    elif total_impacted >= 7 or touches_entry_point or in_cycle:
        risk = "high"
    elif total_impacted >= 3:
        risk = "moderate"
    else:
        risk = "low"

    # Build clean React Flow subgraph laid out left-to-right by BFS depth
    by_depth: dict[int, list[str]] = defaultdict(list)
    for path, depth in best_depth.items():
        by_depth[depth].append(path)

    subgraph_nodes: list[GraphNode] = []
    for depth in sorted(by_depth.keys()):
        col_paths = sorted(by_depth[depth], key=lambda p: (-best_conf[p], p))
        for row_idx, path in enumerate(col_paths):
            rec = file_map[path]
            subgraph_nodes.append(
                GraphNode(
                    id=path,
                    label=rec.name,
                    node_type="file",
                    path=path,
                    language=rec.language,
                    layer="Target" if depth == 0 else rec.layer,
                    cluster=rec.cluster,
                    loc=rec.loc,
                    complexity=rec.complexity,
                    symbol_count=rec.symbol_count,
                    fan_in=rec.fan_in,
                    fan_out=rec.fan_out,
                    is_entry_point=rec.is_entry_point,
                    is_test=rec.is_test,
                    file_count=1,
                    x=round(depth * 300.0, 1),
                    y=round(row_idx * 116.0, 1),
                    analysis_type=best_atype[path],
                )
            )

    subgraph_edges: list[GraphEdge] = []
    included = set(best_depth.keys())
    for (dep_file, tgt_file), (econf, eatype, eres) in sorted(subgraph_edge_pairs.items()):
        if dep_file in included and tgt_file in included:
            res_lit: Literal["internal_verified", "internal_heuristic", "cluster_aggregate"] = (
                "internal_verified" if eres == "internal_verified" else "internal_heuristic"
            )
            subgraph_edges.append(
                GraphEdge(
                    id=f"impact::{dep_file}->{tgt_file}",
                    source=tgt_file,
                    target=dep_file,
                    label=f"impact ({int(round(econf * 100))}%)",
                    weight=1,
                    resolution=res_lit,
                    analysis_type=eatype,
                    confidence=round(econf, 3),
                    is_cycle=in_cycle and any(tgt_file in c and dep_file in c for c in cycles),
                )
            )

    notes: list[str] = [
        "Blast radius traces reverse static imports; dynamic dispatch, reflection, or runtime DI are not guaranteed to appear.",
        "Confidence scores and the 0.82 per-hop attenuation factor are heuristic prioritization scores (not calibrated probabilities of runtime breakage).",
    ]
    if target_type == "symbol" and target_symbol_name:
        notes.append(
            f"Dependents explicitly importing or calling `{target_symbol_name}` receive a higher heuristic score (0.95) than file-only importers (0.70)."
        )
    if in_cycle:
        notes.append("Target file participates in a circular dependency cycle — changes may cascade bidirectionally.")
    if touches_entry_point:
        notes.append("Blast radius reaches an application entry point — validate end-to-end startup and smoke tests.")
    if affected_tests:
        notes.append(f"{len(affected_tests)} test file(s) directly or transitively depend on this target.")

    return ImpactResponse(
        repo_id=repo_id,
        target_type=target_type,
        target_id=target_id,
        target_file=target_file,
        target_label=target_label,
        direct_count=direct_count,
        indirect_count=indirect_count,
        total_impacted=total_impacted,
        affected_tests=affected_tests,
        touches_entry_point=touches_entry_point,
        in_cycle=in_cycle,
        risk_level=risk,
        impacted=impacted_items,
        subgraph_nodes=subgraph_nodes,
        subgraph_edges=subgraph_edges,
        notes=notes,
    )


def list_git_commits(repo_root: Path, limit: int = 25) -> list[CommitInfo]:
    """Return recent commits from a local Git repository using safe read-only git flags."""
    limit = max(1, min(limit, 100))
    if not (repo_root / ".git").exists():
        return []
    proc = safe_git_command(
        ["log", f"-n{limit}", "--format=%H%x1f%h%x1f%s%x1f%an%x1f%cI"],
        cwd=repo_root,
        timeout=15,
    )
    if proc.returncode != 0:
        return []
    commits: list[CommitInfo] = []
    for line in proc.stdout.splitlines():
        parts = line.split("\x1f")
        if len(parts) != 5:
            continue
        sha, short_sha, msg, author, date = parts
        commits.append(
            CommitInfo(
                sha=sha.strip(),
                short_sha=short_sha.strip(),
                message=msg.strip()[:200],
                author=author.strip()[:100],
                date=date.strip(),
            )
        )
    return commits


def _extract_commit_snapshot(
    repo_root: Path,
    ref: str,
    dest_dir: Path,
    max_files: int,
    max_total_bytes: int,
    max_file_bytes: int,
) -> Path:
    clean_ref = validate_git_ref(ref)
    verify = safe_git_command(
        ["rev-parse", "--verify", "--quiet", f"{clean_ref}^{{commit}}"],
        cwd=repo_root,
        timeout=15,
    )
    if verify.returncode != 0:
        raise SecurityValidationError(f"Unknown or invalid Git commit ref: {clean_ref}")

    tar_bytes = safe_git_archive_bytes(
        repo_root=repo_root,
        ref=clean_ref,
        max_bytes=max_total_bytes,
        timeout=30,
    )

    return safe_extract_tarball(
        tar_bytes=tar_bytes,
        dest_dir=dest_dir,
        max_files=max_files,
        max_total_bytes=max_total_bytes,
        max_file_bytes=max_file_bytes,
        strip_top_level=False,
    )


def compare_commits(
    repo_id: str,
    repo_root: Path,
    base_ref: str,
    head_ref: str,
    snapshot_analyzer: Callable[[Path], tuple[list[FileRecord], dict[str, str]]],
    max_files: int = 10_000,
    max_total_bytes: int = 157_286_400,
    max_file_bytes: int = 1_048_576,
) -> CompareResponse:
    """Safely archive and compare architecture between two Git refs without running hooks or mutating working tree."""
    clean_base = validate_git_ref(base_ref)
    clean_head = validate_git_ref(head_ref)

    if not (repo_root / ".git").exists():
        raise SecurityValidationError("Commit comparison requires a local Git repository with .git history.")

    with tempfile.TemporaryDirectory(prefix="repopilot_cmp_") as tmp:
        tmp_path = Path(tmp)
        base_dir = _extract_commit_snapshot(
            repo_root, clean_base, tmp_path / "base", max_files, max_total_bytes, max_file_bytes
        )
        head_dir = _extract_commit_snapshot(
            repo_root, clean_head, tmp_path / "head", max_files, max_total_bytes, max_file_bytes
        )

        base_files, base_contents = snapshot_analyzer(base_dir)
        head_files, head_contents = snapshot_analyzer(head_dir)

    base_map = {f.path: f for f in base_files}
    head_map = {f.path: f for f in head_files}

    base_paths = set(base_map.keys())
    head_paths = set(head_map.keys())

    files_added = sorted(head_paths - base_paths)
    files_removed = sorted(base_paths - head_paths)

    files_modified: list[str] = []
    for p in sorted(base_paths & head_paths):
        b_hash = hashlib.sha256(base_contents.get(p, "").encode("utf-8", errors="replace")).hexdigest()
        h_hash = hashlib.sha256(head_contents.get(p, "").encode("utf-8", errors="replace")).hexdigest()
        if b_hash != h_hash:
            files_modified.append(p)

    def _edge_set(flist: list[FileRecord]) -> set[tuple[str, str]]:
        edges: set[tuple[str, str]] = set()
        for f in flist:
            for imp in f.imports:
                if imp.resolution in ("internal_verified", "internal_heuristic") and imp.target_file:
                    edges.add((f.path, imp.target_file))
        return edges

    base_edges = _edge_set(base_files)
    head_edges = _edge_set(head_files)

    edges_added = [
        {"source": s, "target": t} for (s, t) in sorted(head_edges - base_edges)
    ]
    edges_removed = [
        {"source": s, "target": t} for (s, t) in sorted(base_edges - head_edges)
    ]

    base_comp = sum(f.complexity for f in base_files)
    head_comp = sum(f.complexity for f in head_files)
    base_loc = sum(f.loc for f in base_files)
    head_loc = sum(f.loc for f in head_files)
    base_syms = sum(f.symbol_count for f in base_files)
    head_syms = sum(f.symbol_count for f in head_files)

    comp_delta = head_comp - base_comp
    loc_delta = head_loc - base_loc
    sym_delta = head_syms - base_syms

    summary = (
        f"Compared {clean_base} -> {clean_head}: "
        f"+{len(files_added)} / -{len(files_removed)} / ~{len(files_modified)} files, "
        f"+{len(edges_added)} / -{len(edges_removed)} dependency edges, "
        f"LOC {loc_delta:+d}, complexity {comp_delta:+d}, symbols {sym_delta:+d}."
    )

    details: dict[str, Any] = {
        "base_total_files": len(base_files),
        "head_total_files": len(head_files),
        "base_total_loc": base_loc,
        "head_total_loc": head_loc,
        "base_total_complexity": base_comp,
        "head_total_complexity": head_comp,
    }

    return CompareResponse(
        repo_id=repo_id,
        base_ref=clean_base,
        head_ref=clean_head,
        files_added=files_added,
        files_removed=files_removed,
        files_modified=files_modified,
        edges_added=edges_added,
        edges_removed=edges_removed,
        complexity_delta=comp_delta,
        loc_delta=loc_delta,
        symbol_delta=sym_delta,
        summary=summary,
        details=details,
    )
