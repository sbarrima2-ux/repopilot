"""Linguist-inspired language, framework, dependency manifest, and documentation health detection."""

from __future__ import annotations

import json
import re
import tomllib
from pathlib import PurePosixPath
from typing import Literal

from repopilot.models import DocHealth, ExternalDependency, FileRecord, FrameworkDetection

TierType = Literal["tier1_ast", "tier2_structural", "metadata", "other"]

SKIP_DIRS: frozenset[str] = frozenset(
    {
        "node_modules",
        ".git",
        ".hg",
        ".svn",
        "dist",
        "build",
        "__pycache__",
        ".venv",
        "venv",
        ".env",
        "env",
        ".next",
        ".nuxt",
        "coverage",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".eggs",
        "target",
        "vendor",
        ".idea",
        ".vscode",
        ".gradle",
        ".turbo",
        ".cache",
        "htmlcov",
        "site-packages",
        ".parcel-cache",
        "out",
        "_static",
    }
)

SKIP_EXACT_FILES: frozenset[str] = frozenset(
    {
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "poetry.lock",
        "cargo.lock",
        "pipfile.lock",
        "composer.lock",
        "gemfile.lock",
        "go.sum",
        "uv.lock",
        "bun.lockb",
        ".ds_store",
        "thumbs.db",
    }
)

SKIP_SUFFIXES: tuple[str, ...] = (
    ".min.js",
    ".min.css",
    ".bundle.js",
    ".chunk.js",
    ".map",
    ".pyc",
    ".pyo",
    ".pyd",
    ".so",
    ".dylib",
    ".dll",
    ".exe",
    ".o",
    ".a",
    ".obj",
    ".class",
    ".jar",
    ".war",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".bmp",
    ".tiff",
    ".svgz",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".tgz",
    ".bz2",
    ".xz",
    ".7z",
    ".rar",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".otf",
    ".mp3",
    ".mp4",
    ".mov",
    ".avi",
    ".wav",
    ".flac",
    ".mkv",
    ".sqlite",
    ".sqlite3",
    ".db",
    ".bin",
    ".wasm",
    ".ico",
)

EXTENSION_MAP: dict[str, tuple[str, TierType]] = {
    ".py": ("Python", "tier1_ast"),
    ".pyi": ("Python", "tier1_ast"),
    ".js": ("JavaScript", "tier1_ast"),
    ".mjs": ("JavaScript", "tier1_ast"),
    ".cjs": ("JavaScript", "tier1_ast"),
    ".jsx": ("JavaScript", "tier1_ast"),
    ".ts": ("TypeScript", "tier1_ast"),
    ".mts": ("TypeScript", "tier1_ast"),
    ".cts": ("TypeScript", "tier1_ast"),
    ".tsx": ("TypeScript", "tier1_ast"),
    ".go": ("Go", "tier2_structural"),
    ".rs": ("Rust", "tier2_structural"),
    ".java": ("Java", "tier2_structural"),
    ".c": ("C", "tier2_structural"),
    ".h": ("C", "tier2_structural"),
    ".cpp": ("C++", "tier2_structural"),
    ".cc": ("C++", "tier2_structural"),
    ".cxx": ("C++", "tier2_structural"),
    ".hpp": ("C++", "tier2_structural"),
    ".hh": ("C++", "tier2_structural"),
    ".hxx": ("C++", "tier2_structural"),
    ".json": ("JSON", "metadata"),
    ".yaml": ("YAML", "metadata"),
    ".yml": ("YAML", "metadata"),
    ".toml": ("TOML", "metadata"),
    ".md": ("Markdown", "metadata"),
    ".mdx": ("Markdown", "metadata"),
    ".rst": ("reStructuredText", "metadata"),
    ".html": ("HTML", "metadata"),
    ".htm": ("HTML", "metadata"),
    ".css": ("CSS", "metadata"),
    ".scss": ("SCSS", "metadata"),
    ".sass": ("SCSS", "metadata"),
    ".less": ("CSS", "metadata"),
    ".sql": ("SQL", "metadata"),
    ".sh": ("Shell", "metadata"),
    ".bash": ("Shell", "metadata"),
    ".zsh": ("Shell", "metadata"),
    ".xml": ("XML", "metadata"),
    ".ini": ("INI", "metadata"),
    ".cfg": ("INI", "metadata"),
    ".graphql": ("GraphQL", "metadata"),
    ".gql": ("GraphQL", "metadata"),
    ".proto": ("Protobuf", "metadata"),
    ".rb": ("Ruby", "other"),
    ".php": ("PHP", "other"),
    ".cs": ("C#", "other"),
    ".kt": ("Kotlin", "other"),
    ".swift": ("Swift", "other"),
    ".txt": ("Text", "metadata"),
}

EXACT_FILENAME_MAP: dict[str, tuple[str, TierType]] = {
    "dockerfile": ("Dockerfile", "metadata"),
    "makefile": ("Makefile", "metadata"),
    "gnumakefile": ("Makefile", "metadata"),
    "cmakelists.txt": ("CMake", "metadata"),
    "pyproject.toml": ("TOML", "metadata"),
    "cargo.toml": ("TOML", "metadata"),
    "go.mod": ("Go Module", "metadata"),
    "gemfile": ("Ruby", "metadata"),
    "justfile": ("Makefile", "metadata"),
    "procfile": ("Procfile", "metadata"),
}

_CONFIG_BASENAMES: frozenset[str] = frozenset(
    {
        "pyproject.toml",
        "setup.py",
        "setup.cfg",
        "package.json",
        "tsconfig.json",
        "jsconfig.json",
        "dockerfile",
        "makefile",
        "cmakelists.txt",
        "cargo.toml",
        "go.mod",
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
        "settings.gradle",
        "settings.gradle.kts",
        "requirements.txt",
        "requirements-dev.txt",
        "pipfile",
        "pytest.ini",
        "tox.ini",
        ".eslintrc",
        ".eslintrc.json",
        ".eslintrc.js",
        ".eslintrc.cjs",
        "eslint.config.js",
        "eslint.config.mjs",
        "eslint.config.ts",
        ".prettierrc",
        ".prettierrc.json",
        "prettier.config.js",
        "ruff.toml",
        ".ruff.toml",
        ".flake8",
        "mypy.ini",
        ".env.example",
        ".gitignore",
        ".dockerignore",
        ".editorconfig",
    }
)


def should_skip_dir(dir_name: str) -> bool:
    """Return True if a directory name is vendored, generated, or VCS metadata."""
    lower = dir_name.lower()
    if lower in SKIP_DIRS:
        return True
    if lower.endswith(".egg-info"):
        return True
    return False


SECRET_EXACT_FILES: frozenset[str] = frozenset(
    {
        ".env",
        ".npmrc",
        ".pypirc",
        ".netrc",
        "id_rsa",
        "id_ed25519",
        "id_ecdsa",
        "id_dsa",
        "credentials.json",
        "service-account.json",
    }
)

SECRET_SUFFIXES: tuple[str, ...] = (
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".jks",
    ".keystore",
)

SAFE_ENV_TEMPLATES: frozenset[str] = frozenset(
    {".env.example", ".env.sample", ".env.template", ".env.dist"}
)


def should_skip_file(rel_path: str) -> bool:
    """Return True if a file should be excluded as binary, lockfile, secret, or generated asset."""
    p = PurePosixPath(rel_path)
    name_lower = p.name.lower()
    if name_lower in SKIP_EXACT_FILES:
        return True
    if name_lower in SECRET_EXACT_FILES:
        return True
    if name_lower.startswith(".env.") and name_lower not in SAFE_ENV_TEMPLATES:
        return True
    if any(name_lower.endswith(sfx) for sfx in SECRET_SUFFIXES):
        return True
    if any(name_lower.endswith(sfx) for sfx in SKIP_SUFFIXES):
        return True
    return False


def is_binary_bytes(sample: bytes) -> bool:
    """Heuristic binary check: NUL byte in first 8 KB."""
    if not sample:
        return False
    chunk = sample[:8192]
    return b"\x00" in chunk


def detect_language(rel_path: str, content_head: str = "") -> tuple[str, TierType]:
    """Detect language name and analysis tier from filename, extension, or shebang."""
    p = PurePosixPath(rel_path)
    name_lower = p.name.lower()

    if name_lower in EXACT_FILENAME_MAP:
        return EXACT_FILENAME_MAP[name_lower]
    if name_lower.startswith("dockerfile."):
        return ("Dockerfile", "metadata")

    ext = p.suffix.lower()
    if ext in EXTENSION_MAP:
        return EXTENSION_MAP[ext]

    # Inspect shebang on extensionless scripts
    if content_head.startswith("#!"):
        first_line = content_head.splitlines()[0].lower()
        if "python" in first_line:
            return ("Python", "tier1_ast")
        if "node" in first_line or "deno" in first_line or "bun" in first_line:
            return ("JavaScript", "tier1_ast")
        if "bash" in first_line or "sh" in first_line or "zsh" in first_line:
            return ("Shell", "metadata")

    return ("Other", "other")


def is_test_file(rel_path: str) -> bool:
    """Return True if a file path matches standard test directory or naming conventions."""
    p = PurePosixPath(rel_path)
    parts_lower = [part.lower() for part in p.parts[:-1]]
    name_lower = p.name.lower()

    if any(seg in {"tests", "test", "__tests__", "spec", "specs", "e2e"} for seg in parts_lower):
        return True
    if name_lower == "conftest.py":
        return True
    if name_lower.startswith("test_") and name_lower.endswith(".py"):
        return True
    if name_lower.endswith("_test.py") or name_lower.endswith("_test.go") or name_lower.endswith("_test.rs"):
        return True
    if re.search(r"\.(test|spec)\.(js|jsx|ts|tsx|mjs|cjs)$", name_lower):
        return True
    if name_lower.endswith("test.java") or name_lower.endswith("tests.java"):
        return True
    return False


def is_config_file(rel_path: str) -> bool:
    """Return True if a file is a build, package, tooling, or CI configuration file."""
    p = PurePosixPath(rel_path)
    name_lower = p.name.lower()
    rel_lower = rel_path.lower()

    if name_lower in _CONFIG_BASENAMES:
        return True
    if rel_lower.startswith(".github/workflows/") and (name_lower.endswith(".yml") or name_lower.endswith(".yaml")):
        return True
    if name_lower.startswith(("vite.config.", "vitest.config.", "next.config.", "nuxt.config.", "tailwind.config.", "jest.config.", "webpack.config.", "docker-compose", "compose.", "requirements")):
        return True
    if name_lower.startswith("dockerfile"):
        return True
    return False


def is_doc_file(rel_path: str) -> bool:
    """Return True if a file is repository documentation."""
    p = PurePosixPath(rel_path)
    name_lower = p.name.lower()
    parts_lower = [part.lower() for part in p.parts[:-1]]
    if p.suffix.lower() in {".md", ".mdx", ".rst", ".adoc"}:
        return True
    if name_lower in {"license", "license.txt", "copying", "readme", "changelog", "contributing", "authors", "notice"}:
        return True
    if any(seg in {"docs", "doc", "documentation"} for seg in parts_lower):
        return True
    return False


def parse_external_dependencies(
    file_contents: dict[str, str],
) -> list[ExternalDependency]:
    """Parse third-party dependencies from package manifests deterministically."""
    deps: list[ExternalDependency] = []
    seen: set[tuple[str, str, str]] = set()

    def _add(name: str, ecosystem: str, version_spec: str | None, manifest_path: str) -> None:
        clean = name.strip()
        if not clean:
            return
        key = (clean.lower(), ecosystem, manifest_path)
        if key in seen:
            return
        seen.add(key)
        deps.append(
            ExternalDependency(
                name=clean,
                ecosystem=ecosystem,
                version_spec=version_spec.strip() if version_spec else None,
                manifest_path=manifest_path,
            )
        )

    for rel_path, text in sorted(file_contents.items()):
        name_lower = PurePosixPath(rel_path).name.lower()

        if name_lower == "package.json":
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict):
                for section in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                    block = data.get(section)
                    if isinstance(block, dict):
                        for pkg, ver in block.items():
                            _add(str(pkg), "npm", str(ver) if ver is not None else None, rel_path)

        elif name_lower == "pyproject.toml":
            try:
                data = tomllib.loads(text)
            except Exception:
                continue
            project = data.get("project")
            if isinstance(project, dict):
                for req in project.get("dependencies") or []:
                    if isinstance(req, str):
                        pkg, ver = _split_python_req(req)
                        _add(pkg, "pypi", ver, rel_path)
                opt = project.get("optional-dependencies")
                if isinstance(opt, dict):
                    for group_reqs in opt.values():
                        if isinstance(group_reqs, list):
                            for req in group_reqs:
                                if isinstance(req, str):
                                    pkg, ver = _split_python_req(req)
                                    _add(pkg, "pypi", ver, rel_path)
            # Poetry format support
            poetry = data.get("tool", {}).get("poetry", {}) if isinstance(data.get("tool"), dict) else {}
            if isinstance(poetry, dict):
                for section in ("dependencies", "dev-dependencies"):
                    block = poetry.get(section)
                    if isinstance(block, dict):
                        for pkg, spec in block.items():
                            if pkg.lower() == "python":
                                continue
                            ver = spec if isinstance(spec, str) else (spec.get("version") if isinstance(spec, dict) else None)
                            _add(str(pkg), "pypi", str(ver) if ver else None, rel_path)

        elif name_lower.startswith("requirements") and name_lower.endswith(".txt"):
            for raw_line in text.splitlines():
                line = raw_line.split("#", 1)[0].strip()
                if not line or line.startswith(("-", "--")):
                    continue
                pkg, ver = _split_python_req(line)
                _add(pkg, "pypi", ver, rel_path)

        elif name_lower == "go.mod":
            in_require_block = False
            for raw_line in text.splitlines():
                line = raw_line.split("//", 1)[0].strip()
                if not line:
                    continue
                if line.startswith("require ("):
                    in_require_block = True
                    continue
                if in_require_block and line == ")":
                    in_require_block = False
                    continue
                if line.startswith("require "):
                    parts = line[len("require "):].strip().split()
                    if len(parts) >= 2:
                        _add(parts[0], "go", parts[1], rel_path)
                elif in_require_block:
                    parts = line.split()
                    if len(parts) >= 2:
                        _add(parts[0], "go", parts[1], rel_path)

        elif name_lower == "cargo.toml":
            try:
                data = tomllib.loads(text)
            except Exception:
                continue
            for section in ("dependencies", "dev-dependencies", "build-dependencies"):
                block = data.get(section)
                if isinstance(block, dict):
                    for pkg, spec in block.items():
                        ver = spec if isinstance(spec, str) else (spec.get("version") if isinstance(spec, dict) else None)
                        _add(str(pkg), "cargo", str(ver) if ver else None, rel_path)

    return deps


def _split_python_req(req: str) -> tuple[str, str | None]:
    cleaned = req.split(";", 1)[0].strip()
    m = re.match(r"^([A-Za-z0-9_.-]+)(?:\[[^\]]+\])?\s*(.*)$", cleaned)
    if not m:
        return cleaned, None
    return m.group(1), (m.group(2).strip() or None)


def detect_frameworks(
    file_paths: list[str],
    external_deps: list[ExternalDependency],
) -> list[FrameworkDetection]:
    """Detect frameworks, build tools, and ecosystems with explicit static file evidence."""
    dep_map: dict[str, list[str]] = {}
    for dep in external_deps:
        dep_map.setdefault(dep.name.lower(), []).append(dep.manifest_path)

    path_by_lower = {p.lower(): p for p in file_paths}
    detections: list[FrameworkDetection] = []
    seen_names: set[str] = set()

    def _add(name: str, category: str, evidence: list[str]) -> None:
        if name in seen_names or not evidence:
            return
        seen_names.add(name)
        deduped = list(dict.fromkeys(evidence))[:6]
        detections.append(
            FrameworkDetection(
                name=name,
                category=category,
                evidence=deduped,
                analysis_type="verified_static",
            )
        )

    def _find_files(predicate) -> list[str]:
        return [p for p in file_paths if predicate(p)]

    # Dependency-backed framework checks
    dep_rules: list[tuple[str, str, tuple[str, ...]]] = [
        ("React", "Frontend UI", ("react", "react-dom")),
        ("Vite", "Build Tool", ("vite",)),
        ("Next.js", "Full-Stack Framework", ("next",)),
        ("Vue", "Frontend UI", ("vue",)),
        ("Express", "Backend Web", ("express",)),
        ("FastAPI", "Backend API", ("fastapi",)),
        ("Django", "Backend Web", ("django",)),
        ("Flask", "Backend Web", ("flask",)),
        ("SQLAlchemy", "ORM / Database", ("sqlalchemy",)),
        ("Pydantic", "Data Validation", ("pydantic",)),
        ("Pytest", "Testing", ("pytest",)),
        ("Vitest", "Testing", ("vitest",)),
        ("Jest", "Testing", ("jest",)),
        ("Tailwind CSS", "Styling", ("tailwindcss",)),
        ("React Flow", "Visualization", ("@xyflow/react", "reactflow")),
        ("TypeScript", "Language Tooling", ("typescript",)),
    ]

    for fw_name, category, pkg_keys in dep_rules:
        ev: list[str] = []
        for k in pkg_keys:
            ev.extend(dep_map.get(k, []))
        if fw_name == "Vite":
            ev.extend(_find_files(lambda p: PurePosixPath(p).name.lower().startswith("vite.config.")))
        elif fw_name == "Next.js":
            ev.extend(_find_files(lambda p: PurePosixPath(p).name.lower().startswith("next.config.")))
        elif fw_name == "Tailwind CSS":
            ev.extend(_find_files(lambda p: PurePosixPath(p).name.lower().startswith("tailwind.config.")))
        elif fw_name == "Vitest":
            ev.extend(_find_files(lambda p: PurePosixPath(p).name.lower().startswith("vitest.config.")))
        elif fw_name == "Jest":
            ev.extend(_find_files(lambda p: PurePosixPath(p).name.lower().startswith("jest.config.")))
        elif fw_name == "Pytest":
            ev.extend(_find_files(lambda p: PurePosixPath(p).name.lower() in {"pytest.ini", "conftest.py"}))
        elif fw_name == "TypeScript":
            ev.extend(_find_files(lambda p: PurePosixPath(p).name.lower() == "tsconfig.json"))
        if ev:
            _add(fw_name, category, ev)

    # File-backed ecosystem checks
    docker_files = _find_files(
        lambda p: PurePosixPath(p).name.lower().startswith(("dockerfile", "docker-compose", "compose."))
    )
    if docker_files:
        _add("Docker", "Containerization", docker_files)

    gha_files = _find_files(lambda p: p.lower().startswith(".github/workflows/"))
    if gha_files:
        _add("GitHub Actions", "CI/CD", gha_files)

    go_files = _find_files(lambda p: PurePosixPath(p).name.lower() == "go.mod")
    if go_files:
        _add("Go Modules", "Ecosystem", go_files)

    cargo_files = _find_files(lambda p: PurePosixPath(p).name.lower() == "cargo.toml")
    if cargo_files:
        _add("Rust / Cargo", "Ecosystem", cargo_files)

    maven_files = _find_files(lambda p: PurePosixPath(p).name.lower() == "pom.xml")
    if maven_files:
        _add("Java / Maven", "Build Tool", maven_files)

    gradle_files = _find_files(
        lambda p: PurePosixPath(p).name.lower() in {"build.gradle", "build.gradle.kts"}
    )
    if gradle_files:
        _add("Java / Gradle", "Build Tool", gradle_files)

    cmake_files = _find_files(lambda p: PurePosixPath(p).name.lower() == "cmakelists.txt")
    if cmake_files:
        _add("CMake", "Build Tool", cmake_files)

    if "pyproject.toml" in path_by_lower and not any(d.name == "Python Packaging" for d in detections):
        _add("Python Packaging", "Ecosystem", [path_by_lower["pyproject.toml"]])

    return detections


def compute_doc_health(files: list[FileRecord]) -> DocHealth:
    """Calculate repository documentation health score (0-100) from verified artifacts."""
    readme_path: str | None = None
    contributing_path: str | None = None
    license_path: str | None = None
    has_changelog = False
    doc_files: list[str] = []

    for rec in sorted(files, key=lambda r: (r.path.count("/"), r.path.lower())):
        name_lower = rec.name.lower()
        if readme_path is None and (name_lower == "readme" or name_lower.startswith("readme.")):
            readme_path = rec.path
        if contributing_path is None and name_lower.startswith("contributing"):
            contributing_path = rec.path
        if license_path is None and (name_lower == "license" or name_lower.startswith("license.") or name_lower == "copying"):
            license_path = rec.path
        if name_lower.startswith(("changelog", "changes", "history")):
            has_changelog = True
        if rec.is_doc:
            doc_files.append(rec.path)

    total_symbols = 0
    documented_symbols = 0
    for rec in files:
        if rec.is_test:
            continue
        for sym in rec.symbols:
            if sym.kind in {"function", "async_function", "class", "method", "component", "interface"}:
                total_symbols += 1
                if sym.has_docstring:
                    documented_symbols += 1

    symbol_doc_coverage = (
        round((documented_symbols / total_symbols) * 100.0, 1) if total_symbols > 0 else 0.0
    )

    score = 0
    if readme_path:
        score += 25
    if license_path:
        score += 15
    if contributing_path:
        score += 15
    if has_changelog:
        score += 10
    extra_docs = [d for d in doc_files if d not in {readme_path, contributing_path, license_path}]
    if extra_docs:
        score += 10
    score += int(round((symbol_doc_coverage / 100.0) * 25))
    score = max(0, min(100, score))

    return DocHealth(
        has_readme=readme_path is not None,
        readme_path=readme_path,
        has_contributing=contributing_path is not None,
        contributing_path=contributing_path,
        has_license=license_path is not None,
        license_path=license_path,
        has_changelog=has_changelog,
        doc_files=doc_files[:50],
        symbol_doc_coverage=symbol_doc_coverage,
        score=score,
    )
