"""Ground-truth static analysis accuracy tests for RepoPilot."""

from __future__ import annotations

import json
from pathlib import Path

from repopilot.analyzer.pipeline import RepoPilotService
from repopilot.config import Settings
from repopilot.models import AnalyzeRequest

REPO_ROOT = Path(__file__).resolve().parents[1]
TASKFLOW_DIR = REPO_ROOT / "examples" / "taskflow-fullstack"
POLYGLOT_DIR = REPO_ROOT / "examples" / "polyglot-microservice"


def _service(tmp_path: Path) -> RepoPilotService:
    return RepoPilotService(
        Settings(db_path=tmp_path / "test.db", cache_dir=tmp_path / "cache")
    )


def test_taskflow_ground_truth_dependency_accuracy(tmp_path: Path) -> None:
    svc = _service(tmp_path)
    try:
        truth = json.loads((TASKFLOW_DIR / "GROUND_TRUTH.json").read_text(encoding="utf-8"))

        summary = svc.analyze_repo(AnalyzeRequest(source_type="local", source=str(TASKFLOW_DIR)))
        graph = svc.get_graph(summary.repo_id, mode="files", limit=200)

        expected_edges = {tuple(pair) for pair in truth["expected_internal_edges"]}
        detected_edges = {(e.source, e.target) for e in graph.edges}

        true_positives = expected_edges & detected_edges
        false_positives = detected_edges - expected_edges

        recall = len(true_positives) / len(expected_edges)
        precision = len(true_positives) / len(detected_edges) if detected_edges else 0.0
        # False Discovery Proportion (FDP) = FP / (TP + FP) = 1 - Precision
        false_discovery_proportion = len(false_positives) / len(detected_edges) if detected_edges else 0.0

        assert recall >= 0.90, f"Expected recall >= 0.90, got {recall:.3f}; missing={expected_edges - detected_edges}"
        assert precision >= 0.95, f"Expected precision >= 0.95, got {precision:.3f}; extra={false_positives}"
        assert false_discovery_proportion <= 0.05

        # Dynamic import in web/src/plugins/loader.ts must be flagged as heuristic
        dyn_edges = [
            e for e in graph.edges
            if e.source == "web/src/plugins/loader.ts" and e.target == "web/src/components/TaskBoard.tsx"
        ]
        assert len(dyn_edges) == 1
        assert dyn_edges[0].resolution == "internal_heuristic"
        assert dyn_edges[0].analysis_type == "heuristic"

        # Entry points
        entry_paths = {n.path for n in graph.nodes if n.is_entry_point}
        for ep in truth["expected_entry_points"]:
            assert ep in entry_paths, f"Missing expected entry point: {ep}"

        # Frameworks
        detected_fw = {fw.name for fw in summary.frameworks}
        for fw_name in truth["expected_frameworks"]:
            assert fw_name in detected_fw, f"Missing expected framework: {fw_name}"

        # Contribution Radar checks
        radar = svc.get_radar(summary.repo_id)
        untested = [o for o in radar.opportunities if o.category == "untested_module"]
        assert any(o.file_path == "services/billing.py" for o in untested)
        for item in untested:
            assert item.analysis_type == "heuristic"
            assert "heuristic" in item.note.lower()

        complex_ops = [o for o in radar.opportunities if o.category == "high_complexity"]
        assert any(o.symbol_name == "calculate_workspace_invoice" for o in complex_ops)

        todo_files = {o.file_path for o in radar.opportunities if o.category == "todo_comment"}
        for tf in truth["expected_todo_files"]:
            assert tf in todo_files

        # Codebase GPS provides evidence-backed checkpoints
        gps = svc.get_gps(summary.repo_id)
        assert len(gps.route) >= 4
        assert all(len(cp.evidence) >= 1 for cp in gps.route)

        # Change Impact explicitly discloses heuristic confidence scoring
        impact = svc.get_impact(summary.repo_id, "file", "models/task.py", max_depth=4)
        assert any("heuristic" in note.lower() and "0.82" in note for note in impact.notes)
    finally:
        svc.close()


def test_python_packages_relatives_aliases_lazy_and_ambiguous_names(tmp_path: Path) -> None:
    repo = tmp_path / "py_complex"
    (repo / "pkg").mkdir(parents=True)
    (repo / "svc_a").mkdir(parents=True)
    (repo / "svc_b").mkdir(parents=True)

    (repo / "pkg" / "__init__.py").write_text("INIT_CONST = 42\n", encoding="utf-8")
    (repo / "pkg" / "submod.py").write_text("def helper():\n    return 1\n", encoding="utf-8")
    (repo / "pkg" / "lazy_target.py").write_text("def lazy_fn():\n    return 2\n", encoding="utf-8")
    (repo / "pkg" / "consumer.py").write_text(
        "from . import submod, INIT_CONST\n"
        "from pkg import submod as sm, INIT_CONST as IC\n"
        "from ....too_deep import impossible\n"
        "\n"
        "def run():\n"
        "    from pkg.lazy_target import lazy_fn\n"
        "    return sm.helper() + lazy_fn() + IC\n",
        encoding="utf-8",
    )

    # Duplicate module name `common.py` under two candidate roots (src/ and lib/)
    (repo / "src" / "common.py").parent.mkdir(parents=True)
    (repo / "lib" / "common.py").parent.mkdir(parents=True)
    (repo / "src" / "common.py").write_text("VAL = 1\n", encoding="utf-8")
    (repo / "lib" / "common.py").write_text("VAL = 2\n", encoding="utf-8")
    (repo / "src" / "caller.py").write_text("import common\n", encoding="utf-8")

    # Malformed Python syntax file (must not crash parser)
    (repo / "broken.py").write_text("def broken(:\n    if ???\n", encoding="utf-8")

    svc = _service(tmp_path)
    try:
        summary = svc.analyze_repo(AnalyzeRequest(source_type="local", source=str(repo)))
        consumer = svc.get_file_detail(summary.repo_id, "pkg/consumer.py").file

        targets = {e.target_file for e in consumer.imports if e.target_file}
        assert "pkg/submod.py" in targets
        assert "pkg/__init__.py" in targets
        assert "pkg/lazy_target.py" in targets

        # Over-deep relative import must remain unresolved (never resolve to root)
        over_deep = [e for e in consumer.imports if "too_deep" in e.raw_specifier]
        assert len(over_deep) == 1
        assert over_deep[0].resolution == "unresolved"
        assert over_deep[0].target_file is None

        # Ambiguous bare `import common` must be flagged heuristic rather than verified_static
        caller = svc.get_file_detail(summary.repo_id, "src/caller.py").file
        common_edges = [e for e in caller.imports if e.raw_specifier == "common"]
        assert len(common_edges) == 1
        assert common_edges[0].target_file == "src/common.py"
        assert common_edges[0].resolution == "internal_heuristic"
        assert common_edges[0].analysis_type == "heuristic"
    finally:
        svc.close()


def test_ts_reexports_nested_tsconfig_aliases_dynamic_and_malformed(tmp_path: Path) -> None:
    repo = tmp_path / "ts_complex"
    (repo / "packages" / "ui" / "src").mkdir(parents=True)
    (repo / "shared").mkdir(parents=True)

    # Root tsconfig maps @/* -> shared/*
    (repo / "tsconfig.base.json").write_text(
        '{"compilerOptions": {"baseUrl": ".", "paths": {"@shared/*": ["shared/*"]}}}\n',
        encoding="utf-8",
    )
    (repo / "tsconfig.json").write_text(
        '{"extends": "./tsconfig.base.json", "compilerOptions": {"paths": {"@/*": ["shared/*"]}}}\n',
        encoding="utf-8",
    )
    # Nested tsconfig overrides @/* -> packages/ui/src/* and extends root base
    (repo / "packages" / "ui" / "tsconfig.json").write_text(
        '{"extends": "../../tsconfig.base.json", "compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["src/*"]}}}\n',
        encoding="utf-8",
    )

    (repo / "shared" / "theme.ts").write_text("export const THEME = 'dark';\n", encoding="utf-8")
    (repo / "packages" / "ui" / "src" / "button.ts").write_text("export const Button = () => null;\n", encoding="utf-8")
    (repo / "packages" / "ui" / "src" / "lazy.ts").write_text("export const Lazy = () => null;\n", encoding="utf-8")
    (repo / "packages" / "ui" / "src" / "cjs_mod.js").write_text("module.exports = { ok: true };\n", encoding="utf-8")
    (repo / "packages" / "ui" / "src" / "index.ts").write_text(
        'export { Button } from "@/button";\n'
        'export * from "@shared/theme";\n'
        'import { missing } from "@/does_not_exist";\n'
        'const cjs = require("./cjs_mod");\n'
        'const ignored = require(dynamicVar, "./button");\n'
        'export async function load(name: string) {\n'
        '  const a = await import("./lazy");\n'
        '  const b = await import(name);\n'
        '  return [a, b, cjs, ignored, missing];\n'
        '}\n',
        encoding="utf-8",
    )
    # Malformed TypeScript file (must not crash parser)
    (repo / "packages" / "ui" / "src" / "malformed.ts").write_text(
        "export function broken( { return ;;;\n", encoding="utf-8"
    )

    svc = _service(tmp_path)
    try:
        summary = svc.analyze_repo(AnalyzeRequest(source_type="local", source=str(repo)))
        idx_file = svc.get_file_detail(summary.repo_id, "packages/ui/src/index.ts").file
        by_spec = {e.raw_specifier: e for e in idx_file.imports}

        # Nested tsconfig @/* resolves to packages/ui/src/button.ts (NOT root shared/)
        assert by_spec["@/button"].target_file == "packages/ui/src/button.ts"
        assert by_spec["@/button"].resolution == "internal_verified"

        # Extended base tsconfig @shared/* resolves to shared/theme.ts
        assert by_spec["@shared/theme"].target_file == "shared/theme.ts"
        assert by_spec["@shared/theme"].resolution == "internal_verified"

        # Missing alias must be unresolved + heuristic (NOT verified_static external)
        assert by_spec["@/does_not_exist"].resolution == "unresolved"
        assert by_spec["@/does_not_exist"].analysis_type == "heuristic"

        # CommonJS require("./cjs_mod") verified; require(dynamicVar, "./button") must NOT treat 2nd arg as import
        assert by_spec["./cjs_mod"].target_file == "packages/ui/src/cjs_mod.js"
        assert "./button" not in by_spec

        # Dynamic literal import("./lazy") -> internal_heuristic; dynamic variable import(name) -> unresolved heuristic
        assert by_spec["./lazy"].target_file == "packages/ui/src/lazy.ts"
        assert by_spec["./lazy"].resolution == "internal_heuristic"
        assert by_spec["./lazy"].analysis_type == "heuristic"

        dyn_var_edges = [e for e in idx_file.imports if e.raw_specifier.startswith("<dynamic:")]
        assert len(dyn_var_edges) == 1
        assert dyn_var_edges[0].resolution == "unresolved"
        assert dyn_var_edges[0].analysis_type == "heuristic"
    finally:
        svc.close()


def test_polyglot_cycles_and_tier2_labeling(tmp_path: Path) -> None:
    svc = _service(tmp_path)
    summary = svc.analyze_repo(AnalyzeRequest(source_type="local", source=str(POLYGLOT_DIR)))

    # Circular dependency between pkg/mod_a.py and pkg/mod_b.py
    assert len(summary.circular_dependencies) >= 1
    cycle_sets = [set(c) for c in summary.circular_dependencies]
    assert {"pkg/mod_a.py", "pkg/mod_b.py"} in cycle_sets

    # Tier 2 Go and Rust files must be explicitly labeled tier2_structural
    go_detail = svc.get_file_detail(summary.repo_id, "cmd/server.go")
    rust_detail = svc.get_file_detail(summary.repo_id, "crates/metrics.rs")
    assert go_detail.file.tier == "tier2_structural"
    assert go_detail.file.parser_engine == "tier2-regex"
    assert any(s.name == "HandleHealth" and s.analysis_type == "tier2_structural" for s in go_detail.file.symbols)

    assert rust_detail.file.tier == "tier2_structural"
    assert any(s.name == "increment_counter" and s.analysis_type == "tier2_structural" for s in rust_detail.file.symbols)
