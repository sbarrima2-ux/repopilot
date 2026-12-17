# RepoPilot Benchmarks & Validation

All figures below were measured directly on live multi-run executions using [`benchmarks/run_benchmarks.py`](benchmarks/run_benchmarks.py) and stored verbatim in [`benchmarks/results.json`](benchmarks/results.json). Zero numbers are estimated or fabricated.

---

## Test Environment & Methodology

| Property | Value |
| :--- | :--- |
| **RepoPilot Version** | `0.1.1` |
| **Python** | `3.12.10` |
| **Node.js (Frontend Build / Vitest)** | `24.22.2` (`npm 11.19.1`, `vitest 5.1.2`) |
| **Platform** | `macOS-26.4.1-arm64` (`8` logical cores) |
| **Tree-sitter Grammars** | `python`, `javascript`, `typescript`, `tsx` (`tree-sitter 0.27.0`) |
| **Benchmark Policy** | `1` unmeasured warm-up run followed by `5` measured cold-DB runs (`force_refresh=True`) per repository |
| **Automated Test Suites** | **38/38** backend `pytest` unit/accuracy/security/reliability/integration tests (**82% line coverage**), **2/2** real-browser Playwright E2E tests (local + mocked GitHub), **3/3** frontend `vitest` tests |

---

## 1. Dependency Detection Accuracy (Bundled Fixture + Expanded Synthetic Suites)

### Bundled Multi-Language Ground Truth (`examples/taskflow-fullstack`)
Measured against [`examples/taskflow-fullstack/GROUND_TRUTH.json`](examples/taskflow-fullstack/GROUND_TRUTH.json) (Python + TypeScript/React app with relative imports, `tsconfig.json` `@/*` path aliases, and dynamic `import()`):

| Metric | Formula | Measured Result |
| :--- | :--- | ---: |
| Expected Internal Edges | — | `18` |
| Detected Internal Edges | — | `18` |
| True Positives (`TP`) | — | `18` |
| False Positives (`FP`) | — | `0` |
| False Negatives (`FN`) | — | `0` |
| **Precision** | `TP / (TP + FP)` | **100.0%** (`1.0000`) |
| **Recall** | `TP / (TP + FN)` | **100.0%** (`1.0000`) |
| **False Discovery Proportion (`FDP`)** | `FP / (TP + FP)` | **0.0%** (`0.0000`) |

> **Important Statistical & Generalization Note**:
> - `FP / (TP + FP)` is the **False Discovery Proportion (FDP)** (`1 - Precision`), **not** the False Positive Rate (`FPR = FP / (FP + TN)`). In sparse dependency graphs, `TN` grows quadratically (`O(N^2)`), which would artificially suppress `FPR`; `Precision`, `Recall`, and `FDP` are the informative metrics.
> - Perfect accuracy on a small 18-edge fixture **does not generalize** to all real-world codebases. Complex monorepos with runtime metaprogramming, build-time code generation, or non-standard module resolvers will exhibit lower recall or heuristic/unresolved edges.

### Additional Ground-Truth Edge-Case Suites (`tests/test_accuracy.py`)
- **Python**: package `__init__.py` mixed imports (`from pkg import submod, INIT_CONST`), relative imports, over-deep relative imports (`from ....too_deep` → `unresolved`), aliases, lazy function-body imports, malformed syntax files (error-tolerant CST parsing without crashes), and ambiguous duplicate module names (`src/common.py` vs `lib/common.py` → labeled `internal_heuristic` / `heuristic`).
- **JavaScript / TypeScript**: ES imports, re-exports (`export { x } from`, `export * from`), CommonJS `require()` vs multi-arg dynamic `require(var, "str")`, dynamic `import("./lazy")` (`internal_heuristic`) vs `import(var)` (`unresolved` + `heuristic`), nested `tsconfig.json` overriding root `tsconfig.json` + `extends` + `baseUrl` + `paths`, unresolved aliases (`@/missing` → `unresolved` + `heuristic`), and malformed TS files.
- **Polyglot Cycles & Tier-2 Labeling** (`examples/polyglot-microservice`): circular dependency `pkg/mod_a.py` ↔ `pkg/mod_b.py` verified; Go and Rust files explicitly tagged `tier2_structural` (`tier2-regex`).

---

## 2. Multi-Run Performance, Throughput & Memory Footprint

`1` warm-up run + `5` cold-DB measured runs per repository:

| Benchmark Repository | Files (Code) | LOC | Symbols | Internal Edges | Median Wall Time (ms) | Min–Max (ms) | Stdev (ms) | Median Files/s | Peak Traced RAM (MB) | Process RSS (MB) | Files Graph Query (ms) | Clusters Graph Query (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Small**: `examples/taskflow-fullstack` | 18 (13) | 303 | 26 | 18 | **48.28** | 47.99–51.04 | 1.46 | 372.8 | 0.64 | 76.23 | 1.18 (13 nodes) | 1.08 (7 clusters) |
| **Medium**: RepoPilot monorepo (self) | 104 (64) | 17,877 | 360 | 138 | **1,269.43** | 1,227.52–1,459.95 | 94.59 | 81.9 | 5.83 | 88.47 | 4.85 (65 nodes) | 4.49 (18 clusters) |
| **Large**: Synthetic Py + TS | 503 (500) | 4,003 | 500 | 498 / 498 | **847.85** | 799.68–877.11 | 29.36 | 593.3 | 8.79 | 97.14 | 10.38 (250 capped) | 10.01 (6 clusters) |
| **Extra-Large**: Synthetic Py + TS | 1,203 (1,200) | 9,603 | 1,200 | 1,198 / 1,198 | **1,958.61** | 1,920.97–2,010.18 | 36.66 | 614.2 | 21.83 | 109.47 | 20.59 (250 capped) | 21.63 (6 clusters) |

*Note*: The Medium self-analysis repo has larger real-world files (~279 LOC/code-file avg) than the Synthetic Large/Extra-Large repos (~8 LOC/code-file avg), which is why Medium takes ~1.27s vs ~0.85s for 500 small synthetic files. Both file count and file size drive parsing cost.

---

## 3. Reproducing Benchmarks

```bash
PYTHONPATH=./backend python3 ./benchmarks/run_benchmarks.py
```

Full JSON output is written to [`benchmarks/results.json`](benchmarks/results.json).

---

## 4. Honest Limitations & Scope Boundaries

- **Change Impact Confidence Scores Are Heuristic**: Confidence scores (`0.95` symbol-reference match, `0.70` file-level importer, and the `0.82` per-hop decay factor) are **heuristic prioritization scores**, not independently calibrated probabilities of runtime breakage.
- **Dynamic Runtime Behavior**: Static CST/AST analysis cannot resolve runtime-computed module paths (`importlib.import_module(var)`, `import(expr)` with variables), reflection, monkey-patching, or runtime DI containers. Unresolvable dynamic imports are explicitly marked `unresolved` / `heuristic`.
- **Tier-2 Languages (Go, Rust, Java, C, C++)**: Parsed via bounded structural regex extraction (`tier2_structural`) rather than full Tree-sitter grammars. Cross-package module resolution, generics/macros, and per-function cyclomatic complexity are approximate and clearly labeled as Tier-2.
- **Test Coverage Detection**: Contribution Radar's "Potentially Untested Module" check is strictly a static heuristic based on test-file imports and naming conventions; runtime or integration tests may still cover a flagged module.
- **GitHub Tarballs vs. Local Git**: Public GitHub imports use single-snapshot REST tarballs (so Git commit comparison requires a local `.git` repository), unauthenticated GitHub REST requests are limited to 60/hr per IP, and strict archive limits reject tarballs containing symlinks or individual files >1 MB (`REPOPILOT_MAX_FILE_BYTES`).
