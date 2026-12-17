"""Codebase GPS: evidence-backed architectural landmarks and ordered 'Read First' onboarding route."""

from __future__ import annotations

import hashlib
from typing import Literal

from repopilot.models import FileRecord, GPSCheckpoint, GPSEvidence, GPSLandmark, GPSResponse


def _snippet_from_file(
    file_path: str,
    file_contents: dict[str, str],
    line_num: int | None = None,
    max_chars: int = 160,
) -> tuple[int, str]:
    """Extract a real, non-empty source snippet and its 1-based line number."""
    text = file_contents.get(file_path, "")
    if not text:
        return (1, f"File: {file_path}")
    lines = text.splitlines()
    if line_num is not None and 1 <= line_num <= len(lines):
        snippet = lines[line_num - 1].strip()
        if snippet:
            return (line_num, snippet[:max_chars])
    for idx, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if stripped and not stripped.startswith(("#!", "//", "/*")):
            return (idx, stripped[:max_chars])
    return (1, lines[0].strip()[:max_chars] if lines else file_path)


def _checkpoint_id(category: str, file_path: str) -> str:
    digest = hashlib.sha1(f"{category}:{file_path}".encode("utf-8")).hexdigest()[:10]
    return f"cp_{category}_{digest}"


def _internal_deps(rec: FileRecord) -> list[str]:
    deps: list[str] = []
    seen: set[str] = set()
    for imp in rec.imports:
        if imp.resolution in ("internal_verified", "internal_heuristic") and imp.target_file:
            if imp.target_file != rec.path and imp.target_file not in seen:
                seen.add(imp.target_file)
                deps.append(imp.target_file)
    return deps


def _pick_evidence_line(rec: FileRecord, file_contents: dict[str, str], reason_prefix: str) -> GPSEvidence:
    if rec.symbols:
        top_sym = sorted(
            rec.symbols,
            key=lambda s: (-int(s.exported), -s.complexity, s.start_line),
        )[0]
        line_no, snippet = _snippet_from_file(rec.path, file_contents, top_sym.start_line)
        return GPSEvidence(
            file_path=rec.path,
            line=line_no,
            snippet=snippet,
            reason=f"{reason_prefix} (symbol `{top_sym.name}` at line {line_no})",
        )
    line_no, snippet = _snippet_from_file(rec.path, file_contents, 1)
    return GPSEvidence(
        file_path=rec.path,
        line=line_no,
        snippet=snippet,
        reason=reason_prefix,
    )


def build_codebase_gps(
    repo_id: str,
    files: list[FileRecord],
    file_contents: dict[str, str],
    progress_map: dict[str, bool] | None = None,
) -> GPSResponse:
    """Construct the 6 Codebase GPS landmarks and an ordered 6-10 checkpoint onboarding route."""
    progress = progress_map or {}
    code_files = [f for f in files if f.tier in ("tier1_ast", "tier2_structural")]

    # 1. Entry Points
    entry_files = sorted(
        [f for f in code_files if f.is_entry_point],
        key=lambda f: (-f.fan_out, -f.loc, f.path),
    )
    if not entry_files and code_files:
        # Fallback: non-test files with highest fan_out and low fan_in
        non_test = [f for f in code_files if not f.is_test]
        entry_files = sorted(
            non_test or code_files,
            key=lambda f: (f.fan_in, -f.fan_out, -f.loc, f.path),
        )[:3]

    # 2. Connectors (hubs & shared data/models)
    connector_files = sorted(
        [f for f in code_files if not f.is_test and (f.fan_in >= 2 or f.layer == "Data / Models")],
        key=lambda f: (-f.fan_in, -f.centrality, -f.symbol_count, f.path),
    )
    if not connector_files:
        connector_files = sorted(
            [f for f in code_files if not f.is_test],
            key=lambda f: (-f.fan_in, -f.centrality, f.path),
        )[:4]

    # 3. Business Logic
    logic_files = sorted(
        [
            f
            for f in code_files
            if not f.is_test and f.layer == "Core / Services" and not f.is_entry_point
        ],
        key=lambda f: (-f.complexity, -f.symbol_count, -f.loc, f.path),
    )
    if not logic_files:
        logic_files = sorted(
            [f for f in code_files if not f.is_test],
            key=lambda f: (-f.complexity, -f.loc, f.path),
        )[:5]

    # 4. Interface (API / UI)
    interface_files = sorted(
        [
            f
            for f in code_files
            if not f.is_test and f.layer in ("API / Routes", "UI / Components")
        ],
        key=lambda f: (-f.fan_out - f.fan_in, -f.symbol_count, f.path),
    )

    # 5. Tests
    test_files = sorted(
        [f for f in files if f.is_test],
        key=lambda f: (-f.symbol_count, -f.loc, f.path),
    )

    # 6. Configuration
    config_priority = {
        "pyproject.toml": 0,
        "package.json": 1,
        "tsconfig.json": 2,
        "cargo.toml": 3,
        "go.mod": 4,
        "dockerfile": 5,
        "makefile": 6,
    }
    config_files = sorted(
        [f for f in files if f.is_config or f.layer == "Config"],
        key=lambda f: (config_priority.get(f.name.lower(), 50), f.path.count("/"), f.path),
    )

    landmark_specs: list[
        tuple[
            Literal["entry_points", "connectors", "business_logic", "interface", "tests", "configuration"],
            str,
            str,
            list[FileRecord],
            str,
        ]
    ] = [
        (
            "entry_points",
            "Entry Points",
            "Primary startup modules, CLI entrypoints, servers, and application bootstrappers.",
            entry_files[:5],
            "Detected as execution entry point",
        ),
        (
            "connectors",
            "Core Connectors & Models",
            "Shared schemas, data models, and high-fan-in modules imported across the codebase.",
            connector_files[:5],
            "High fan-in shared dependency",
        ),
        (
            "business_logic",
            "Core Business Logic",
            "Primary domain services, engines, and highest-complexity processing modules.",
            logic_files[:5],
            "Core service module with key domain logic",
        ),
        (
            "interface",
            "API & UI Interface",
            "HTTP route handlers, controllers, and user-facing UI components.",
            interface_files[:5],
            "External API or UI surface",
        ),
        (
            "tests",
            "Tests & Verification",
            "Automated test suites documenting expected behavior and edge cases.",
            test_files[:5],
            "Automated test suite file",
        ),
        (
            "configuration",
            "Project Configuration",
            "Package manifests, compiler settings, build configs, and CI workflows.",
            config_files[:5],
            "Project configuration manifest",
        ),
    ]

    landmarks: list[GPSLandmark] = []
    for cat, title, desc, grp_files, reason in landmark_specs:
        ev = [_pick_evidence_line(rec, file_contents, reason) for rec in grp_files[:3]]
        landmarks.append(
            GPSLandmark(
                category=cat,
                title=title,
                description=desc,
                files=[f.path for f in grp_files],
                evidence=ev,
                analysis_type="verified_static",
            )
        )

    # Ordered 6-10 step onboarding route without duplicate files
    selected_route: list[tuple[str, str, FileRecord, str]] = []
    used_paths: set[str] = set()

    def _add_steps(
        candidates: list[FileRecord],
        category: str,
        title_prefix: str,
        why_template: str,
        max_take: int,
    ) -> None:
        taken = 0
        for rec in candidates:
            if taken >= max_take or len(selected_route) >= 10:
                break
            if rec.path in used_paths:
                continue
            used_paths.add(rec.path)
            selected_route.append((category, title_prefix, rec, why_template))
            taken += 1

    # Stage 1: Entry points (up to 2)
    _add_steps(
        entry_files,
        "entry_points",
        "Start Here",
        "Execution enters here — tracing its imports reveals how the application wires together.",
        max_take=2,
    )
    # Stage 2: Configuration (1)
    _add_steps(
        config_files,
        "configuration",
        "Inspect Manifest & Setup",
        "Defines dependencies, build scripts, and runtime configuration for the project.",
        max_take=1,
    )
    # Stage 3: Hub connectors / models (up to 2)
    _add_steps(
        connector_files,
        "connectors",
        "Understand Shared Contracts",
        "Imported by {fan_in} module(s); knowing these types and helpers unlocks the rest of the repo.",
        max_take=2,
    )
    # Stage 4: Core business logic (up to 2)
    _add_steps(
        logic_files,
        "business_logic",
        "Trace Core Logic",
        "Houses core domain logic ({symbols} {sym_word}, complexity {complexity}).",
        max_take=2,
    )
    # Stage 5: Interface / API / UI (up to 2)
    _add_steps(
        interface_files,
        "interface",
        "Explore External Surface",
        "Exposes the repository's {layer} surface to users or API clients.",
        max_take=2,
    )
    # Stage 6: Tests (1)
    _add_steps(
        test_files,
        "tests",
        "Verify Behavior via Tests",
        "Executable examples demonstrating expected inputs, outputs, and edge cases.",
        max_take=1,
    )

    # Top up to at least 6 checkpoints if repository has enough files
    if len(selected_route) < 6:
        remaining = sorted(
            [f for f in code_files if f.path not in used_paths],
            key=lambda f: (-(f.fan_in + f.fan_out), -f.complexity, -f.loc, f.path),
        )
        _add_steps(
            remaining,
            "business_logic",
            "Key Supporting Module",
            "Important supporting module ({loc} LOC, {symbols} {sym_word}).",
            max_take=6 - len(selected_route),
        )

    route: list[GPSCheckpoint] = []
    for step_idx, (cat, title_prefix, rec, why_tpl) in enumerate(selected_route, start=1):
        cp_id = _checkpoint_id(cat, rec.path)
        top_syms = sorted(
            rec.symbols,
            key=lambda s: (-int(s.exported), -s.complexity, s.start_line),
        )[:5]
        focus_names = [f"{s.parent}.{s.name}" if s.parent else s.name for s in top_syms]
        start_line = top_syms[0].start_line if top_syms else 1
        end_line = min(
            max(start_line + 35, top_syms[0].end_line if top_syms else 40),
            max(1, rec.loc + rec.blank_lines + rec.comment_lines),
        )
        ev = _pick_evidence_line(
            rec,
            file_contents,
            f"{rec.layer} file ({rec.language}, {rec.loc} LOC, fan-in {rec.fan_in}, fan-out {rec.fan_out})",
        )
        sym_word = "symbol" if rec.symbol_count == 1 else "symbols"
        why_read = why_tpl.format(
            fan_in=rec.fan_in,
            fan_out=rec.fan_out,
            symbols=rec.symbol_count,
            sym_word=sym_word,
            complexity=rec.complexity,
            layer=rec.layer,
            loc=rec.loc,
        )
        summary = (
            f"{rec.path} ({rec.language}, {rec.loc} LOC) — "
            f"{rec.symbol_count} {sym_word}, {rec.fan_in} incoming and {rec.fan_out} outgoing dependencies."
        )
        route.append(
            GPSCheckpoint(
                id=cp_id,
                step=step_idx,
                title=f"{title_prefix}: {rec.name}",
                category=cat,
                file_path=rec.path,
                start_line=start_line,
                end_line=max(start_line, end_line),
                focus_symbols=focus_names,
                summary=summary,
                why_read=why_read,
                evidence=[ev],
                next_files=_internal_deps(rec)[:4],
                analysis_type="verified_static",
                completed=bool(progress.get(cp_id, False)),
            )
        )

    completed_count = sum(1 for cp in route if cp.completed)
    return GPSResponse(
        repo_id=repo_id,
        completed_count=completed_count,
        total_checkpoints=len(route),
        landmarks=landmarks,
        route=route,
    )
