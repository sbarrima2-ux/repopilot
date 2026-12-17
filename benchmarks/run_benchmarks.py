"""Reproducible multi-run benchmark suite for RepoPilot.

Measures real wall-clock analysis latency (with explicit warm-up and multiple runs),
peak Python traced memory, process RSS, ground-truth edge precision/recall/FDP
(False Discovery Proportion = FP / (TP + FP)), and graph query latency.
"""

from __future__ import annotations

import json
import platform
import statistics
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

import psutil

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from repopilot import __version__
from repopilot.analyzer.parsers import available_tree_sitter_languages
from repopilot.analyzer.pipeline import RepoPilotService
from repopilot.config import Settings
from repopilot.models import AnalyzeRequest

WARMUP_RUNS = 1
MEASURED_RUNS = 5


def _generate_synthetic_repo(root: Path, num_files: int) -> dict[str, int]:
    """Generate a deterministic Python + TypeScript repository with known edges."""
    py_count = num_files // 2
    ts_count = num_files - py_count
    expected_edges = 0

    (root / "README.md").write_text("# Synthetic Benchmark Repository\n", encoding="utf-8")
    (root / "pyproject.toml").write_text('[project]\nname = "bench"\ndependencies = ["fastapi"]\n', encoding="utf-8")
    (root / "package.json").write_text('{"name": "bench-ui", "dependencies": {"react": "^19.0.0"}}\n', encoding="utf-8")

    packages = ["core", "services", "api", "utils", "models"]
    for idx in range(py_count):
        pkg = packages[idx % len(packages)]
        pkg_dir = root / "py" / pkg
        pkg_dir.mkdir(parents=True, exist_ok=True)
        lines = [f'"""Synthetic module {idx}."""\n']
        if idx > 0:
            prev_idx = idx - 1
            prev_pkg = packages[prev_idx % len(packages)]
            lines.append(f"from py.{prev_pkg}.mod_{prev_idx} import compute_{prev_idx}\n")
            expected_edges += 1
        lines.append(
            f"\ndef compute_{idx}(val: int) -> int:\n"
            f'    """Compute deterministic score."""\n'
            f"    if val > 10:\n"
            f"        return val + {idx}\n"
            f"    elif val < 0:\n"
            f"        return 0\n"
            f"    return val + 1\n"
        )
        (pkg_dir / f"mod_{idx}.py").write_text("".join(lines), encoding="utf-8")

    ts_dirs = ["components", "hooks", "services", "views", "utils"]
    for idx in range(ts_count):
        sub = ts_dirs[idx % len(ts_dirs)]
        d = root / "web" / "src" / sub
        d.mkdir(parents=True, exist_ok=True)
        lines = []
        if idx > 0:
            prev_idx = idx - 1
            prev_sub = ts_dirs[prev_idx % len(ts_dirs)]
            rel = f"./mod_{prev_idx}" if prev_sub == sub else f"../{prev_sub}/mod_{prev_idx}"
            lines.append(f'import {{ calc_{prev_idx} }} from "{rel}";\n')
            expected_edges += 1
        lines.append(
            f"\nexport function calc_{idx}(n: number): number {{\n"
            f"  if (n > 5) {{\n"
            f"    return n * 2 + {idx};\n"
            f"  }}\n"
            f"  return n + 1;\n"
            f"}}\n"
        )
        (d / f"mod_{idx}.ts").write_text("".join(lines), encoding="utf-8")

    return {"expected_edges": expected_edges, "py_files": py_count, "ts_files": ts_count}


def _benchmark_repo(
    name: str,
    repo_dir: Path,
    expected_edges_set: set[tuple[str, str]] | None = None,
    warmup_runs: int = WARMUP_RUNS,
    measured_runs: int = MEASURED_RUNS,
) -> dict:
    proc = psutil.Process()
    wall_samples: list[float] = []
    peak_samples_mb: list[float] = []
    graph_files_samples: list[float] = []
    graph_clusters_samples: list[float] = []
    last_summary = None
    last_g_files = None
    last_g_clusters = None
    rss_after_mb = 0.0

    for run_idx in range(warmup_runs + measured_runs):
        with tempfile.TemporaryDirectory(prefix="repopilot_bench_") as tmp:
            tmp_path = Path(tmp)
            svc = RepoPilotService(Settings(db_path=tmp_path / "bench.db", cache_dir=tmp_path / "cache"))
            try:
                tracemalloc.start()
                t0 = time.perf_counter()
                summary = svc.analyze_repo(
                    AnalyzeRequest(source_type="local", source=str(repo_dir), force_refresh=True)
                )
                wall_ms = (time.perf_counter() - t0) * 1000.0
                _, peak_bytes = tracemalloc.get_traced_memory()
                tracemalloc.stop()

                tg0 = time.perf_counter()
                g_files = svc.get_graph(summary.repo_id, mode="files", limit=250)
                graph_files_ms = (time.perf_counter() - tg0) * 1000.0

                tc0 = time.perf_counter()
                g_clusters = svc.get_graph(summary.repo_id, mode="clusters", limit=250)
                graph_clusters_ms = (time.perf_counter() - tc0) * 1000.0

                if run_idx >= warmup_runs:
                    wall_samples.append(wall_ms)
                    peak_samples_mb.append(peak_bytes / (1024 * 1024))
                    graph_files_samples.append(graph_files_ms)
                    graph_clusters_samples.append(graph_clusters_ms)
                    rss_after_mb = proc.memory_info().rss / (1024 * 1024)
                    last_summary = summary
                    last_g_files = g_files
                    last_g_clusters = g_clusters
            finally:
                svc.close()

    assert last_summary is not None and last_g_files is not None and last_g_clusters is not None
    median_ms = statistics.median(wall_samples)
    stdev_ms = statistics.stdev(wall_samples) if len(wall_samples) > 1 else 0.0

    result = {
        "name": name,
        "total_files": last_summary.total_files,
        "analyzed_code_files": last_summary.analyzed_code_files,
        "total_loc": last_summary.total_loc,
        "total_symbols": last_summary.total_symbols,
        "total_internal_edges": last_summary.total_internal_edges,
        "analysis_median_ms": round(median_ms, 2),
        "analysis_min_ms": round(min(wall_samples), 2),
        "analysis_max_ms": round(max(wall_samples), 2),
        "analysis_stdev_ms": round(stdev_ms, 2),
        "files_per_sec_median": round((last_summary.total_files / (median_ms / 1000.0)) if median_ms > 0 else 0.0, 1),
        "peak_tracemalloc_median_mb": round(statistics.median(peak_samples_mb), 2),
        "rss_after_mb": round(rss_after_mb, 2),
        "graph_files_median_ms": round(statistics.median(graph_files_samples), 2),
        "graph_files_nodes_returned": last_g_files.returned_nodes,
        "graph_files_truncated": last_g_files.truncated,
        "graph_clusters_median_ms": round(statistics.median(graph_clusters_samples), 2),
        "graph_clusters_returned": last_g_clusters.returned_nodes,
    }

    if expected_edges_set is not None:
        detected = {(e.source, e.target) for e in last_g_files.edges}
        tp = len(expected_edges_set & detected)
        fp = len(detected - expected_edges_set)
        fn = len(expected_edges_set - detected)
        precision = tp / len(detected) if detected else 0.0
        recall = tp / len(expected_edges_set) if expected_edges_set else 0.0
        # False Discovery Proportion (FDP) = FP / (TP + FP) = 1 - Precision.
        # Distinct from False Positive Rate (FPR = FP / (FP + TN)).
        fdp = fp / len(detected) if detected else 0.0
        result["accuracy"] = {
            "expected_edges": len(expected_edges_set),
            "detected_edges": len(detected),
            "true_positives": tp,
            "false_positives": fp,
            "false_negatives": fn,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "false_discovery_proportion": round(fdp, 4),
        }
    return result


def main() -> None:
    taskflow_dir = REPO_ROOT / "examples" / "taskflow-fullstack"
    truth = json.loads((taskflow_dir / "GROUND_TRUTH.json").read_text(encoding="utf-8"))
    expected_tf = {tuple(pair) for pair in truth["expected_internal_edges"]}

    runs = []
    runs.append(_benchmark_repo("Small: taskflow-fullstack (ground truth)", taskflow_dir, expected_tf))
    runs.append(_benchmark_repo("Medium: RepoPilot monorepo (self-analysis)", REPO_ROOT))

    for label, count in (("Large: Synthetic 500-file Py+TS", 500), ("Extra-Large: Synthetic 1,200-file Py+TS", 1200)):
        with tempfile.TemporaryDirectory(prefix="repopilot_synth_") as sdir:
            sroot = Path(sdir)
            meta = _generate_synthetic_repo(sroot, count)
            rec = _benchmark_repo(label, sroot)
            rec["synthetic_expected_edges"] = meta["expected_edges"]
            runs.append(rec)

    payload = {
        "repopilot_version": __version__,
        "methodology": {
            "warmup_runs": WARMUP_RUNS,
            "measured_runs": MEASURED_RUNS,
            "cache_mode": "cold_db_per_run_with_force_refresh",
            "metric_note": "Accuracy uses Precision = TP/(TP+FP), Recall = TP/(TP+FN), and False Discovery Proportion (FDP) = FP/(TP+FP). Small-fixture accuracy does not generalize to all real-world codebases.",
        },
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "cpu_count": psutil.cpu_count(logical=True),
            "tree_sitter_languages": available_tree_sitter_languages(),
        },
        "benchmarks": runs,
    }
    out_path = REPO_ROOT / "benchmarks" / "results.json"
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
