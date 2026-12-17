"""Contribution Radar: ranked, evidence-backed contribution opportunities and project conventions."""

from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import PurePosixPath
from typing import Any

from repopilot.models import (
    DifficultyLevel,
    FileRecord,
    ProjectConvention,
    RadarOpportunity,
    RadarResponse,
)

_UNTESTED_NOTE = (
    "Heuristic estimate based on static test-file imports and naming; "
    "runtime or integration tests may still cover this module."
)


def _opp_id(prefix: str, key: str) -> str:
    return f"{prefix}_{hashlib.sha1(key.encode('utf-8')).hexdigest()[:10]}"


def detect_project_conventions(
    files: list[FileRecord],
    file_contents: dict[str, str],
) -> tuple[list[ProjectConvention], str | None]:
    """Detect repository linting, formatting, typing, CI, and contribution conventions."""
    conventions: list[ProjectConvention] = []
    contributing_path: str | None = None
    seen: set[str] = set()

    def _add(name: str, detail: str, evidence_path: str) -> None:
        if name in seen:
            return
        seen.add(name)
        conventions.append(ProjectConvention(name=name, detail=detail, evidence_path=evidence_path))

    for rec in sorted(files, key=lambda f: (f.path.count("/"), f.path.lower())):
        name_low = rec.name.lower()
        path_low = rec.path.lower()
        text = file_contents.get(rec.path, "")

        if contributing_path is None and name_low.startswith("contributing"):
            contributing_path = rec.path
            _add("Contribution Guide", f"Read {rec.path} before opening a pull request.", rec.path)

        if name_low in ("ruff.toml", ".ruff.toml"):
            _add("Ruff Linter / Formatter", "Python linting and formatting configured via Ruff.", rec.path)
        elif name_low == "pyproject.toml":
            if "[tool.ruff" in text:
                _add("Ruff Linter / Formatter", "Python linting and formatting configured in pyproject.toml.", rec.path)
            if "[tool.pytest" in text or "pytest" in text:
                _add("Pytest Suite", "Run automated Python tests with pytest.", rec.path)
            if "[tool.mypy" in text:
                _add("Mypy Type Checking", "Static Python type checks configured via mypy.", rec.path)
            if "[tool.black" in text:
                _add("Black Formatting", "Python formatting configured via Black.", rec.path)

        if name_low.startswith(("eslint.config.", ".eslintrc")):
            _add("ESLint", "JavaScript/TypeScript linting configured with ESLint.", rec.path)
        if name_low.startswith(("prettier.config.", ".prettierrc")):
            _add("Prettier", "Code formatting enforced via Prettier.", rec.path)
        if name_low == "tsconfig.json":
            strict_note = " (strict mode enabled)" if '"strict": true' in text or '"strict":true' in text else ""
            _add("TypeScript Compiler", f"TypeScript type checking configured{strict_note}.", rec.path)
        if name_low.startswith("vitest.config."):
            _add("Vitest Suite", "Frontend unit tests configured with Vitest.", rec.path)
        if name_low.startswith("jest.config."):
            _add("Jest Suite", "JavaScript/TypeScript tests configured with Jest.", rec.path)
        if path_low.startswith(".github/workflows/") and name_low.endswith((".yml", ".yaml")):
            _add("GitHub Actions CI", "Automated CI checks run on pull requests via GitHub Actions.", rec.path)
        if name_low == ".editorconfig":
            _add("EditorConfig", "Shared indentation and line-ending conventions.", rec.path)

    return conventions, contributing_path


def build_contribution_radar(
    repo_id: str,
    files: list[FileRecord],
    file_contents: dict[str, str],
    github_issues: list[dict[str, Any]] | None = None,
) -> RadarResponse:
    """Discover and rank contribution opportunities with honest static vs heuristic labels."""
    opportunities: list[RadarOpportunity] = []
    conventions, contributing_path = detect_project_conventions(files, file_contents)

    # 1. GitHub good first issue / help wanted issues
    for issue in (github_issues or [])[:15]:
        title = str(issue.get("title") or "").strip()
        url = str(issue.get("html_url") or issue.get("url") or "").strip()
        number = issue.get("number")
        labels = [str(lb) for lb in (issue.get("labels") or [])]
        if not title:
            continue
        is_good_first = any("good first issue" in lb.lower() for lb in labels)
        diff: DifficultyLevel = "starter" if is_good_first else "intermediate"
        label_str = ", ".join(labels[:4]) if labels else "open issue"
        opportunities.append(
            RadarOpportunity(
                id=_opp_id("gh", f"{number}:{url or title}"),
                category="good_first_issue",
                title=f"#{number}: {title}" if number else title,
                description=f"Open GitHub issue tagged [{label_str}].",
                difficulty=diff,
                impact="high" if is_good_first else "medium",
                url=url or None,
                evidence=f"GitHub issue labels: {label_str}",
                analysis_type="github_issue",
                note="Fetched from public GitHub repository issues.",
            )
        )

    # Build static test coverage index (imported targets + normalized test stems)
    test_files = [f for f in files if f.is_test]
    tested_by_import: set[str] = set()
    test_stems: set[str] = set()
    for tf in test_files:
        stem = PurePosixPath(tf.path).stem.lower()
        for prefix in ("test_", "spec_"):
            if stem.startswith(prefix):
                stem = stem[len(prefix) :]
        for suffix in ("_test", ".test", ".spec", "_spec", "test", "tests"):
            if stem.endswith(suffix) and len(stem) > len(suffix):
                stem = stem[: -len(suffix)]
        if stem:
            test_stems.add(stem)
        for imp in tf.imports:
            if imp.target_file:
                tested_by_import.add(imp.target_file)

    # 2. Missing documentation on exported/complex public symbols
    missing_doc_candidates: list[tuple[int, FileRecord, Any]] = []
    for rec in files:
        if rec.is_test or rec.tier != "tier1_ast":
            continue
        for sym in rec.symbols:
            if (
                sym.exported
                and not sym.has_docstring
                and sym.kind in ("function", "async_function", "class", "component", "method")
                and not sym.name.startswith("_")
                and (sym.complexity >= 3 or (sym.end_line - sym.start_line) >= 12 or rec.fan_in >= 2)
            ):
                priority_score = sym.complexity * 3 + rec.fan_in * 4 + (sym.end_line - sym.start_line)
                missing_doc_candidates.append((priority_score, rec, sym))

    missing_doc_candidates.sort(key=lambda item: (-item[0], item[1].path, item[2].start_line))
    for _, rec, sym in missing_doc_candidates[:18]:
        qual = f"{sym.parent}.{sym.name}" if sym.parent else sym.name
        sym_loc = max(1, sym.end_line - sym.start_line + 1)
        impact = "high" if rec.fan_in >= 3 or sym.complexity >= 8 else "medium"
        opportunities.append(
            RadarOpportunity(
                id=_opp_id("doc", sym.id),
                category="missing_docs",
                title=f"Document `{qual}` in {rec.name}",
                description=(
                    f"Exported {sym.kind.replace('_', ' ')} `{qual}` ({sym_loc} lines, "
                    f"complexity {sym.complexity}) has no docstring or JSDoc comment."
                ),
                difficulty="starter",
                impact=impact,
                file_path=rec.path,
                line=sym.start_line,
                symbol_name=qual,
                evidence=f"Verified via {rec.parser_engine} at {rec.path}:{sym.start_line} (exported=True, has_docstring=False).",
                analysis_type="verified_static",
            )
        )

    # 3. Potentially untested core modules (explicit heuristic)
    untested_candidates: list[FileRecord] = []
    for rec in files:
        if rec.is_test or rec.is_config or rec.is_doc:
            continue
        if rec.tier not in ("tier1_ast", "tier2_structural"):
            continue
        if rec.loc < 25 or rec.symbol_count == 0 or rec.name == "__init__.py":
            continue
        stem_low = PurePosixPath(rec.path).stem.lower()
        if rec.path in tested_by_import or stem_low in test_stems:
            continue
        untested_candidates.append(rec)

    untested_candidates.sort(key=lambda r: (-r.fan_in, -r.complexity, -r.loc, r.path))
    for rec in untested_candidates[:14]:
        diff = "intermediate" if rec.complexity >= 10 or rec.fan_in >= 3 else "starter"
        impact = "high" if rec.fan_in >= 2 or rec.complexity >= 10 else "medium"
        opportunities.append(
            RadarOpportunity(
                id=_opp_id("test", rec.path),
                category="untested_module",
                title=f"Add unit test coverage for {rec.name}",
                description=(
                    f"No static test file was matched by name or direct import for `{rec.path}` "
                    f"({rec.loc} LOC, {rec.symbol_count} symbols, fan-in {rec.fan_in})."
                ),
                difficulty=diff,
                impact=impact,
                file_path=rec.path,
                line=1,
                evidence=(
                    f"Checked {len(test_files)} test file(s): no matching test stem '{PurePosixPath(rec.path).stem}' "
                    f"and no direct test import targeting '{rec.path}'."
                ),
                analysis_type="heuristic",
                note=_UNTESTED_NOTE,
            )
        )

    # 4. High-complexity functions (verified static)
    complex_candidates: list[tuple[int, int, FileRecord, Any]] = []
    for rec in files:
        if rec.is_test or rec.tier != "tier1_ast":
            continue
        for sym in rec.symbols:
            if sym.kind not in ("function", "async_function", "method", "component"):
                continue
            sym_loc = max(1, sym.end_line - sym.start_line + 1)
            if sym.complexity >= 8 or sym_loc >= 60:
                complex_candidates.append((sym.complexity, sym_loc, rec, sym))

    complex_candidates.sort(key=lambda x: (-x[0], -x[1], x[2].path, x[3].start_line))
    for comp, sym_loc, rec, sym in complex_candidates[:15]:
        qual = f"{sym.parent}.{sym.name}" if sym.parent else sym.name
        diff = "advanced" if (comp >= 14 or sym_loc >= 100) else "intermediate"
        impact = "high" if (comp >= 12 or rec.fan_in >= 3) else "medium"
        opportunities.append(
            RadarOpportunity(
                id=_opp_id("cx", sym.id),
                category="high_complexity",
                title=f"Refactor complex {sym.kind.replace('_', ' ')} `{qual}`",
                description=(
                    f"`{qual}` has cyclomatic complexity {comp} across {sym_loc} lines. "
                    f"Extracting focused helper functions can improve readability and testability."
                ),
                difficulty=diff,
                impact=impact,
                file_path=rec.path,
                line=sym.start_line,
                symbol_name=qual,
                evidence=f"Measured via {rec.parser_engine} at {rec.path}:{sym.start_line}-{sym.end_line} (complexity={comp}, loc={sym_loc}).",
                analysis_type="verified_static",
            )
        )

    # 5. Explicit TODO / FIXME / HACK comments (verified static)
    todo_items = []
    for rec in files:
        for todo in rec.todos:
            todo_items.append((rec, todo))

    todo_items.sort(key=lambda pair: (0 if pair[1].tag == "FIXME" else 1, pair[0].path, pair[1].line))
    for rec, todo in todo_items[:15]:
        opportunities.append(
            RadarOpportunity(
                id=_opp_id("todo", f"{todo.file_path}:{todo.line}:{todo.text}"),
                category="todo_comment",
                title=f"Resolve {todo.tag} in {rec.name}:{todo.line}",
                description=todo.text,
                difficulty="starter",
                impact="medium" if todo.tag == "FIXME" else "low",
                file_path=todo.file_path,
                line=todo.line,
                evidence=f"Source comment at {todo.file_path}:{todo.line}: {todo.tag} {todo.text[:100]}",
                analysis_type="verified_static",
            )
        )

    # Sort deterministically: starter -> intermediate -> advanced, high -> medium -> low, good_first_issue prioritized
    diff_rank = {"starter": 0, "intermediate": 1, "advanced": 2}
    impact_rank = {"high": 0, "medium": 1, "low": 2}
    cat_rank = {
        "good_first_issue": 0,
        "missing_docs": 1,
        "todo_comment": 2,
        "untested_module": 3,
        "high_complexity": 4,
    }
    opportunities.sort(
        key=lambda o: (
            diff_rank.get(o.difficulty, 9),
            impact_rank.get(o.impact, 9),
            cat_rank.get(o.category, 9),
            o.file_path or "",
            o.line or 0,
            o.title,
        )
    )

    by_difficulty = dict(Counter(o.difficulty for o in opportunities))
    by_category = dict(Counter(o.category for o in opportunities))

    return RadarResponse(
        repo_id=repo_id,
        total_opportunities=len(opportunities),
        by_difficulty=by_difficulty,
        by_category=by_category,
        conventions=conventions,
        contributing_guide_path=contributing_path,
        opportunities=opportunities,
    )
