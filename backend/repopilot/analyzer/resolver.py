"""Static import resolver mapping raw import specifiers to repository files or external packages."""

from __future__ import annotations

import json
import posixpath
import re
import sys
from pathlib import PurePosixPath
from typing import Literal

from repopilot.analyzer.parsers import RawImport
from repopilot.models import ExternalDependency, ImportEdge

_PY_STDLIB: frozenset[str] = getattr(sys, "stdlib_module_names", frozenset())

_NODE_BUILTINS: frozenset[str] = frozenset(
    {
        "assert",
        "buffer",
        "child_process",
        "cluster",
        "crypto",
        "dgram",
        "dns",
        "events",
        "fs",
        "http",
        "http2",
        "https",
        "inspector",
        "module",
        "net",
        "os",
        "path",
        "perf_hooks",
        "process",
        "querystring",
        "readline",
        "stream",
        "string_decoder",
        "timers",
        "tls",
        "tty",
        "url",
        "util",
        "v8",
        "vm",
        "worker_threads",
        "zlib",
    }
)

_JS_EXTENSIONS: tuple[str, ...] = (
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".mts",
    ".cts",
    ".json",
)


def _strip_jsonc(raw: str) -> str:
    """Remove // comments, /* */ comments, and trailing commas from tsconfig/jsconfig."""
    no_block = re.sub(r"/\*.*?\*/", "", raw, flags=re.DOTALL)
    # Remove // comments not inside strings (best-effort safe line stripper)
    cleaned_lines: list[str] = []
    for line in no_block.splitlines():
        in_str = False
        esc = False
        out: list[str] = []
        i = 0
        while i < len(line):
            ch = line[i]
            if esc:
                out.append(ch)
                esc = False
            elif ch == "\\" and in_str:
                out.append(ch)
                esc = True
            elif ch == '"':
                in_str = not in_str
                out.append(ch)
            elif not in_str and ch == "/" and i + 1 < len(line) and line[i + 1] == "/":
                break
            else:
                out.append(ch)
            i += 1
        cleaned_lines.append("".join(out))
    no_comments = "\n".join(cleaned_lines)
    return re.sub(r",\s*([}\]])", r"\1", no_comments)


class ImportResolver:
    """Resolves raw imports across Python, JS/TS, and Tier 2 languages within a repository."""

    def __init__(
        self,
        all_files: list[str],
        file_contents: dict[str, str],
        external_deps: list[ExternalDependency],
    ) -> None:
        self.all_files_set: set[str] = set(all_files)
        self.all_files: list[str] = all_files
        self.external_pkg_names: set[str] = {d.name.lower() for d in external_deps}
        self.external_pkg_norm: set[str] = {d.name.lower().replace("-", "_") for d in external_deps}

        # Python module index: dotted.name -> rel_path (and all candidates for ambiguity checks)
        self.py_module_index: dict[str, str] = {}
        self.py_module_candidates: dict[str, list[str]] = {}
        self.py_roots: list[str] = [""]
        self._build_python_index()

        # TS/JS tsconfig paths: list of (config_dir, base_url_rel, alias_prefix, target_prefixes)
        self.ts_aliases: list[tuple[str, str, str, list[str]]] = []
        self.ts_base_urls: list[tuple[str, str]] = []
        self._load_ts_configs(file_contents)

        # Go module name (if go.mod exists)
        self.go_module_prefix: str | None = self._extract_go_module(file_contents)

        # Basename index for Tier 2 C/C++ header fallback
        self.by_suffix: dict[str, list[str]] = {}
        for f in all_files:
            name = PurePosixPath(f).name
            self.by_suffix.setdefault(name, []).append(f)

    def _build_python_index(self) -> None:
        candidate_roots: set[str] = {""}
        for path in self.all_files:
            parts = PurePosixPath(path).parts
            if len(parts) >= 2 and parts[0] in ("src", "backend", "lib", "app", "packages"):
                candidate_roots.add(parts[0])
            if len(parts) >= 3 and parts[1] == "src":
                candidate_roots.add(f"{parts[0]}/src")
            if PurePosixPath(path).name == "pyproject.toml" and len(parts) > 1:
                parent = "/".join(parts[:-1])
                candidate_roots.add(parent)
                candidate_roots.add(f"{parent}/src")

        self.py_roots = sorted(candidate_roots, key=lambda r: (r.count("/"), r))

        for path in self.all_files:
            if not path.endswith((".py", ".pyi")):
                continue
            for root in self.py_roots:
                rel = path
                if root:
                    prefix = root + "/"
                    if not path.startswith(prefix):
                        continue
                    rel = path[len(prefix) :]
                no_ext = rel[:-4] if rel.endswith(".pyi") else rel[:-3]
                if no_ext.endswith("/__init__"):
                    mod = no_ext[: -len("/__init__")].replace("/", ".")
                elif no_ext == "__init__":
                    continue
                else:
                    mod = no_ext.replace("/", ".")
                if mod:
                    cands = self.py_module_candidates.setdefault(mod, [])
                    if path not in cands:
                        cands.append(path)
                    if mod not in self.py_module_index:
                        self.py_module_index[mod] = path

    def _load_ts_configs(self, file_contents: dict[str, str]) -> None:
        config_names = ("tsconfig.json", "tsconfig.app.json", "tsconfig.base.json", "jsconfig.json")
        parsed_configs: dict[str, dict] = {}
        for path, text in file_contents.items():
            name = PurePosixPath(path).name.lower()
            if name not in config_names:
                continue
            try:
                data = json.loads(_strip_jsonc(text))
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict):
                parsed_configs[path] = data

        for path, data in parsed_configs.items():
            cfg_dir = str(PurePosixPath(path).parent)
            if cfg_dir == ".":
                cfg_dir = ""

            # Merge one-level local relative `extends` if present
            merged_opts: dict = {}
            extends_ref = data.get("extends")
            if isinstance(extends_ref, str) and extends_ref.startswith("."):
                ext_rel = posixpath.normpath(posixpath.join(cfg_dir, extends_ref))
                if not ext_rel.endswith(".json"):
                    ext_rel += ".json"
                parent_cfg = parsed_configs.get(ext_rel)
                if isinstance(parent_cfg, dict) and isinstance(parent_cfg.get("compilerOptions"), dict):
                    merged_opts.update(parent_cfg["compilerOptions"])

            opts = data.get("compilerOptions")
            if isinstance(opts, dict):
                merged_opts.update(opts)
            if not merged_opts:
                continue

            base_url = merged_opts.get("baseUrl")
            clean_base = base_url if isinstance(base_url, str) and base_url.strip() else "."
            if isinstance(base_url, str) and base_url.strip():
                self.ts_base_urls.append((cfg_dir, clean_base))

            paths = merged_opts.get("paths")
            if isinstance(paths, dict):
                for alias_pattern, targets in paths.items():
                    if not isinstance(alias_pattern, str) or not isinstance(targets, list):
                        continue
                    clean_targets = [str(t) for t in targets if isinstance(t, str)]
                    if clean_targets:
                        self.ts_aliases.append((cfg_dir, clean_base, alias_pattern, clean_targets))

        # Deepest nested tsconfig takes precedence over root tsconfig
        self.ts_aliases.sort(key=lambda item: (-item[0].count("/") - (1 if item[0] else 0), item[0]))
        self.ts_base_urls.sort(key=lambda item: (-item[0].count("/") - (1 if item[0] else 0), item[0]))

    def _extract_go_module(self, file_contents: dict[str, str]) -> str | None:
        for path, text in file_contents.items():
            if PurePosixPath(path).name.lower() == "go.mod":
                for line in text.splitlines():
                    m = re.match(r"^\s*module\s+(\S+)", line)
                    if m:
                        return m.group(1).strip()
        return None

    def resolve_file_imports(
        self,
        source_file: str,
        language: str,
        raw_imports: list[RawImport],
    ) -> list[ImportEdge]:
        edges: list[ImportEdge] = []
        for raw in raw_imports:
            if language == "Python":
                edges.extend(self._resolve_python(source_file, raw))
            elif language in ("JavaScript", "TypeScript"):
                edges.append(self._resolve_js_ts(source_file, raw))
            else:
                edges.append(self._resolve_tier2(source_file, language, raw))
        return edges

    def _resolve_python(self, source_file: str, raw: RawImport) -> list[ImportEdge]:
        spec = raw.raw_specifier.strip()
        if not spec:
            return []

        # Relative import
        if raw.is_relative or spec.startswith("."):
            level = raw.relative_level or (len(spec) - len(spec.lstrip(".")))
            mod_part = spec.lstrip(".")
            src_dir = PurePosixPath(source_file).parent
            base_parts = list(src_dir.parts)
            up = max(0, level - 1)
            if up > len(base_parts):
                # Over-deep relative import escapes package/repository root -> unresolved
                return [
                    ImportEdge(
                        source_file=source_file,
                        target_file=None,
                        raw_specifier=spec,
                        imported_names=raw.imported_names,
                        line=raw.line,
                        resolution="unresolved",
                        analysis_type="verified_static",
                        confidence=0.0,
                    )
                ]
            target_base = "/".join(base_parts[: len(base_parts) - up])

            if mod_part:
                target = self._probe_python_path(target_base, mod_part.replace(".", "/"))
                if target:
                    return [
                        ImportEdge(
                            source_file=source_file,
                            target_file=target,
                            raw_specifier=spec,
                            imported_names=raw.imported_names,
                            line=raw.line,
                            resolution="internal_verified",
                            analysis_type="verified_static",
                            confidence=1.0,
                        )
                    ]
            else:
                # `from . import foo, bar` -> check sibling modules AND preserve __init__.py for non-module symbols
                resolved_edges: list[ImportEdge] = []
                non_module_names: list[str] = []
                for name in raw.imported_names:
                    if name == "*":
                        non_module_names.append(name)
                        continue
                    sub_target = self._probe_python_path(target_base, name)
                    if sub_target and sub_target != source_file:
                        resolved_edges.append(
                            ImportEdge(
                                source_file=source_file,
                                target_file=sub_target,
                                raw_specifier=f"{spec}{name}",
                                imported_names=[name],
                                line=raw.line,
                                resolution="internal_verified",
                                analysis_type="verified_static",
                                confidence=1.0,
                            )
                        )
                    else:
                        non_module_names.append(name)

                pkg_init = f"{target_base}/__init__.py" if target_base else "__init__.py"
                if (non_module_names or not resolved_edges) and pkg_init in self.all_files_set and pkg_init != source_file:
                    resolved_edges.append(
                        ImportEdge(
                            source_file=source_file,
                            target_file=pkg_init,
                            raw_specifier=spec,
                            imported_names=non_module_names or raw.imported_names,
                            line=raw.line,
                            resolution="internal_verified",
                            analysis_type="verified_static",
                            confidence=1.0,
                        )
                    )
                if resolved_edges:
                    return resolved_edges

            return [
                ImportEdge(
                    source_file=source_file,
                    target_file=None,
                    raw_specifier=spec,
                    imported_names=raw.imported_names,
                    line=raw.line,
                    resolution="unresolved",
                    analysis_type="verified_static",
                    confidence=0.0,
                )
            ]

        # Absolute Python import
        if spec in self.py_module_index:
            cands = self.py_module_candidates.get(spec, [self.py_module_index[spec]])
            is_ambiguous = len(cands) > 1
            if is_ambiguous:
                src_parts = PurePosixPath(source_file).parts[:-1]
                def _shared_prefix(p: str) -> int:
                    p_parts = PurePosixPath(p).parts[:-1]
                    cnt = 0
                    for a, b in zip(src_parts, p_parts):
                        if a == b:
                            cnt += 1
                        else:
                            break
                    return cnt
                target = max(cands, key=lambda p: (_shared_prefix(p), -len(p)))
            else:
                target = cands[0]

            res_kind: Literal["internal_verified", "internal_heuristic"] = (
                "internal_heuristic" if is_ambiguous else "internal_verified"
            )
            atype: Literal["verified_static", "heuristic"] = (
                "heuristic" if is_ambiguous else "verified_static"
            )
            conf = 0.65 if is_ambiguous else 1.0

            # If importing submodules via `from pkg import submod, init_sym`, preserve both
            sub_edges: list[ImportEdge] = []
            non_sub_names: list[str] = []
            if target.endswith("__init__.py") and raw.imported_names:
                for nm in raw.imported_names:
                    sub_mod = f"{spec}.{nm}"
                    if sub_mod in self.py_module_index:
                        sub_cands = self.py_module_candidates.get(sub_mod, [self.py_module_index[sub_mod]])
                        sub_amb = len(sub_cands) > 1
                        sub_edges.append(
                            ImportEdge(
                                source_file=source_file,
                                target_file=sub_cands[0],
                                raw_specifier=sub_mod,
                                imported_names=[nm],
                                line=raw.line,
                                resolution="internal_heuristic" if sub_amb else "internal_verified",
                                analysis_type="heuristic" if sub_amb else "verified_static",
                                confidence=0.65 if sub_amb else 1.0,
                            )
                        )
                    else:
                        non_sub_names.append(nm)
            if sub_edges:
                if non_sub_names and target != source_file:
                    sub_edges.append(
                        ImportEdge(
                            source_file=source_file,
                            target_file=target,
                            raw_specifier=spec,
                            imported_names=non_sub_names,
                            line=raw.line,
                            resolution=res_kind,
                            analysis_type=atype,
                            confidence=conf,
                        )
                    )
                return sub_edges
            return [
                ImportEdge(
                    source_file=source_file,
                    target_file=target,
                    raw_specifier=spec,
                    imported_names=raw.imported_names,
                    line=raw.line,
                    resolution=res_kind,
                    analysis_type=atype,
                    confidence=conf,
                )
            ]

        # Try trimming trailing symbol (e.g. import pkg.mod.func -> pkg.mod)
        parts = spec.split(".")
        for i in range(len(parts) - 1, 0, -1):
            prefix = ".".join(parts[:i])
            if prefix in self.py_module_index:
                return [
                    ImportEdge(
                        source_file=source_file,
                        target_file=self.py_module_index[prefix],
                        raw_specifier=spec,
                        imported_names=raw.imported_names or [parts[i]],
                        line=raw.line,
                        resolution="internal_verified",
                        analysis_type="verified_static",
                        confidence=0.95,
                    )
                ]

        top = parts[0]
        if top in _PY_STDLIB or top.lower() in self.external_pkg_norm or top.lower() in self.external_pkg_names:
            return [
                ImportEdge(
                    source_file=source_file,
                    target_file=None,
                    raw_specifier=spec,
                    imported_names=raw.imported_names,
                    line=raw.line,
                    resolution="external",
                    analysis_type="verified_static",
                    confidence=1.0,
                )
            ]

        # Any top-level non-relative Python module not found locally is typically third-party
        return [
            ImportEdge(
                source_file=source_file,
                target_file=None,
                raw_specifier=spec,
                imported_names=raw.imported_names,
                line=raw.line,
                resolution="external",
                analysis_type="heuristic",
                confidence=0.7,
            )
        ]

    def _probe_python_path(self, base_dir: str, rel_mod_path: str) -> str | None:
        prefix = f"{base_dir}/{rel_mod_path}" if base_dir else rel_mod_path
        prefix = posixpath.normpath(prefix)
        for candidate in (f"{prefix}.py", f"{prefix}.pyi", f"{prefix}/__init__.py"):
            if candidate in self.all_files_set:
                return candidate
        return None

    def _probe_js_path(self, raw_rel: str) -> str | None:
        norm = re.sub(r"^(\./)+", "", posixpath.normpath(raw_rel)).lstrip("/")
        if norm in self.all_files_set:
            return norm

        # Handle TypeScript ESM convention: import './foo.js' -> './foo.ts' / './foo.tsx'
        if norm.endswith((".js", ".mjs", ".cjs")):
            stem = norm.rsplit(".", 1)[0]
            for ext in (".ts", ".tsx", ".mts", ".cts", ".jsx", ".js"):
                cand = stem + ext
                if cand in self.all_files_set:
                    return cand

        for ext in _JS_EXTENSIONS:
            cand = norm + ext
            if cand in self.all_files_set:
                return cand
        for idx_ext in (".ts", ".tsx", ".js", ".jsx", ".mjs"):
            cand = f"{norm}/index{idx_ext}"
            if cand in self.all_files_set:
                return cand
        return None

    def _resolve_js_ts(self, source_file: str, raw: RawImport) -> ImportEdge:
        spec = raw.raw_specifier.strip()
        is_dyn = raw.is_dynamic

        # Relative import
        if spec.startswith("."):
            src_dir = str(PurePosixPath(source_file).parent)
            joined = posixpath.normpath(posixpath.join("" if src_dir == "." else src_dir, spec))
            target = self._probe_js_path(joined)
            if target:
                return ImportEdge(
                    source_file=source_file,
                    target_file=target,
                    raw_specifier=spec,
                    imported_names=raw.imported_names,
                    line=raw.line,
                    resolution="internal_heuristic" if is_dyn else "internal_verified",
                    analysis_type="heuristic" if is_dyn else "verified_static",
                    confidence=0.6 if is_dyn else 1.0,
                )
            return ImportEdge(
                source_file=source_file,
                target_file=None,
                raw_specifier=spec,
                imported_names=raw.imported_names,
                line=raw.line,
                resolution="unresolved",
                analysis_type="heuristic" if is_dyn else "verified_static",
                confidence=0.0,
            )

        if spec.startswith("<dynamic:"):
            return ImportEdge(
                source_file=source_file,
                target_file=None,
                raw_specifier=spec,
                imported_names=raw.imported_names,
                line=raw.line,
                resolution="unresolved",
                analysis_type="heuristic",
                confidence=0.0,
            )

        # Check tsconfig/jsconfig paths aliases (deepest nested config first)
        for cfg_dir, base_url, alias_pattern, targets in self.ts_aliases:
            if cfg_dir and not source_file.startswith(cfg_dir + "/"):
                continue
            matched_rest: str | None = None
            if "*" in alias_pattern:
                prefix, suffix = alias_pattern.split("*", 1)
                if spec.startswith(prefix) and spec.endswith(suffix) and len(spec) >= len(prefix) + len(suffix):
                    matched_rest = spec[len(prefix) : len(spec) - len(suffix) if suffix else None]
            elif spec == alias_pattern:
                matched_rest = ""

            if matched_rest is not None:
                for tgt_pat in targets:
                    replaced = tgt_pat.replace("*", matched_rest)
                    base_join = posixpath.normpath(posixpath.join(cfg_dir, base_url, replaced))
                    target = self._probe_js_path(base_join)
                    if target:
                        return ImportEdge(
                            source_file=source_file,
                            target_file=target,
                            raw_specifier=spec,
                            imported_names=raw.imported_names,
                            line=raw.line,
                            resolution="internal_heuristic" if is_dyn else "internal_verified",
                            analysis_type="heuristic" if is_dyn else "verified_static",
                            confidence=0.6 if is_dyn else 1.0,
                        )

        # Check tsconfig baseUrl resolution without explicit paths
        for cfg_dir, base_url in self.ts_base_urls:
            if cfg_dir and not source_file.startswith(cfg_dir + "/"):
                continue
            base_join = posixpath.normpath(posixpath.join(cfg_dir, base_url, spec))
            target = self._probe_js_path(base_join)
            if target:
                return ImportEdge(
                    source_file=source_file,
                    target_file=target,
                    raw_specifier=spec,
                    imported_names=raw.imported_names,
                    line=raw.line,
                    resolution="internal_heuristic" if is_dyn else "internal_verified",
                    analysis_type="heuristic" if is_dyn else "verified_static",
                    confidence=0.6 if is_dyn else 1.0,
                )

        # Bare specifier -> external npm/node package
        pkg_root = spec
        if spec.startswith("node:"):
            pkg_root = spec[5:]
        elif spec.startswith("@"):
            parts = spec.split("/")
            pkg_root = "/".join(parts[:2]) if len(parts) >= 2 else spec
        else:
            pkg_root = spec.split("/", 1)[0]

        if (
            spec.startswith("node:")
            or pkg_root in _NODE_BUILTINS
            or pkg_root.lower() in self.external_pkg_names
        ):
            return ImportEdge(
                source_file=source_file,
                target_file=None,
                raw_specifier=spec,
                imported_names=raw.imported_names,
                line=raw.line,
                resolution="external",
                analysis_type="heuristic" if is_dyn else "verified_static",
                confidence=0.6 if is_dyn else 1.0,
            )

        if spec.startswith(("@/", "~/", "#")):
            return ImportEdge(
                source_file=source_file,
                target_file=None,
                raw_specifier=spec,
                imported_names=raw.imported_names,
                line=raw.line,
                resolution="unresolved",
                analysis_type="heuristic",
                confidence=0.0,
            )

        if not spec.startswith("/"):
            return ImportEdge(
                source_file=source_file,
                target_file=None,
                raw_specifier=spec,
                imported_names=raw.imported_names,
                line=raw.line,
                resolution="external",
                analysis_type="heuristic",
                confidence=0.7,
            )

        return ImportEdge(
            source_file=source_file,
            target_file=None,
            raw_specifier=spec,
            imported_names=raw.imported_names,
            line=raw.line,
            resolution="unresolved",
            analysis_type="heuristic" if is_dyn else "verified_static",
            confidence=0.0,
        )

    def _resolve_tier2(self, source_file: str, language: str, raw: RawImport) -> ImportEdge:
        spec = raw.raw_specifier.strip()
        target: str | None = None

        if language in ("C", "C++"):
            if raw.is_relative:
                src_dir = str(PurePosixPath(source_file).parent)
                joined = posixpath.normpath(posixpath.join("" if src_dir == "." else src_dir, spec))
                if joined in self.all_files_set:
                    target = joined
                else:
                    # Try matching suffix in include/ or repo
                    base = PurePosixPath(spec).name
                    cands = [f for f in self.by_suffix.get(base, []) if f.endswith(spec)]
                    if len(cands) == 1:
                        target = cands[0]
            if target:
                return ImportEdge(
                    source_file=source_file,
                    target_file=target,
                    raw_specifier=spec,
                    line=raw.line,
                    resolution="internal_verified",
                    analysis_type="tier2_structural",
                    confidence=0.9,
                )
            return ImportEdge(
                source_file=source_file,
                target_file=None,
                raw_specifier=spec,
                line=raw.line,
                resolution="external" if not raw.is_relative else "unresolved",
                analysis_type="tier2_structural",
                confidence=0.7 if not raw.is_relative else 0.0,
            )

        if language == "Go" and self.go_module_prefix and spec.startswith(self.go_module_prefix):
            sub_dir = spec[len(self.go_module_prefix) :].lstrip("/")
            go_targets = [
                f
                for f in self.all_files
                if f.endswith(".go")
                and not f.endswith("_test.go")
                and str(PurePosixPath(f).parent).strip(".") == sub_dir
            ]
            if go_targets:
                return ImportEdge(
                    source_file=source_file,
                    target_file=sorted(go_targets)[0],
                    raw_specifier=spec,
                    line=raw.line,
                    resolution="internal_heuristic",
                    analysis_type="tier2_structural",
                    confidence=0.75,
                )

        if language == "Rust" and spec.startswith(("crate::", "self::", "super::")):
            parts = [p for p in spec.split("::") if p]
            if parts[0] == "crate":
                rel_parts = parts[1:]
                for end in (len(rel_parts), max(0, len(rel_parts) - 1)):
                    sub = "/".join(rel_parts[:end])
                    for cand in (f"src/{sub}.rs", f"src/{sub}/mod.rs"):
                        if cand in self.all_files_set:
                            target = cand
                            break
                    if target:
                        break
            if target:
                return ImportEdge(
                    source_file=source_file,
                    target_file=target,
                    raw_specifier=spec,
                    line=raw.line,
                    resolution="internal_heuristic",
                    analysis_type="tier2_structural",
                    confidence=0.75,
                )

        if language == "Java":
            rel_java = spec.replace(".", "/") + ".java"
            cands = [f for f in self.all_files if f.endswith("/" + rel_java) or f == rel_java]
            if len(cands) == 1:
                return ImportEdge(
                    source_file=source_file,
                    target_file=cands[0],
                    raw_specifier=spec,
                    line=raw.line,
                    resolution="internal_heuristic",
                    analysis_type="tier2_structural",
                    confidence=0.8,
                )

        return ImportEdge(
            source_file=source_file,
            target_file=None,
            raw_specifier=spec,
            line=raw.line,
            resolution="external",
            analysis_type="tier2_structural",
            confidence=0.7,
        )
