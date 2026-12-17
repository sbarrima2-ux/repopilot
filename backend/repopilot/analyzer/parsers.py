"""Tier 1 (Tree-sitter + Python AST) and Tier 2 (structural regex) source code parsers."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from repopilot.models import AnalysisType, SymbolInfo, TodoItem

# Optional Tree-sitter imports (always preferred for Tier 1 when available)
_TS_LANGUAGES: dict[str, Any] = {}
_TS_PARSER_CLS: Any = None

try:
    import tree_sitter as _ts

    _TS_PARSER_CLS = _ts.Parser
    try:
        import tree_sitter_python as _ts_py

        _TS_LANGUAGES["python"] = _ts.Language(_ts_py.language())
    except Exception:
        pass
    try:
        import tree_sitter_javascript as _ts_js

        _TS_LANGUAGES["javascript"] = _ts.Language(_ts_js.language())
    except Exception:
        pass
    try:
        import tree_sitter_typescript as _ts_ts

        _TS_LANGUAGES["typescript"] = _ts.Language(_ts_ts.language_typescript())
        _TS_LANGUAGES["tsx"] = _ts.Language(_ts_ts.language_tsx())
    except Exception:
        pass
except Exception:
    pass


def available_tree_sitter_languages() -> list[str]:
    """Return sorted list of active Tree-sitter grammar names."""
    return sorted(_TS_LANGUAGES.keys())


@dataclass
class RawImport:
    """Unresolved import reference extracted from a source file."""

    raw_specifier: str
    imported_names: list[str] = field(default_factory=list)
    line: int = 1
    is_relative: bool = False
    relative_level: int = 0
    is_dynamic: bool = False
    analysis_type: AnalysisType = "verified_static"


@dataclass
class ParsedFile:
    """Structured parse output for a single file."""

    parser_engine: str = "none"
    loc: int = 0
    blank_lines: int = 0
    comment_lines: int = 0
    complexity: int = 0
    max_symbol_complexity: int = 0
    symbols: list[SymbolInfo] = field(default_factory=list)
    raw_imports: list[RawImport] = field(default_factory=list)
    todos: list[TodoItem] = field(default_factory=list)
    has_main_guard: bool = False


_TODO_RE = re.compile(r"(?:#|//|/\*|\*)\s*\b(TODO|FIXME|HACK|XXX)\b[:\s-]*(.*)$", re.IGNORECASE)


def _count_lines(text: str, language: str) -> tuple[int, int, int]:
    """Return (code_loc, blank_lines, comment_lines)."""
    lines = text.splitlines()
    blank = 0
    comment = 0
    code = 0
    in_block_comment = False

    hash_comment_langs = {"Python", "Shell", "YAML", "TOML", "Ruby", "Dockerfile", "Makefile", "CMake", "INI"}
    slash_comment_langs = {"JavaScript", "TypeScript", "Go", "Rust", "Java", "C", "C++", "C#", "Kotlin", "Swift", "CSS", "SCSS"}

    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            blank += 1
            continue
        if language in hash_comment_langs:
            if stripped.startswith("#"):
                comment += 1
            else:
                code += 1
        elif language in slash_comment_langs:
            if in_block_comment:
                comment += 1
                if "*/" in stripped:
                    in_block_comment = False
            elif stripped.startswith("//"):
                comment += 1
            elif stripped.startswith("/*"):
                comment += 1
                if "*/" not in stripped:
                    in_block_comment = True
            else:
                code += 1
        else:
            code += 1
    return code, blank, comment


def _extract_todos(file_path: str, text: str) -> list[TodoItem]:
    todos: list[TodoItem] = []
    for idx, line in enumerate(text.splitlines(), start=1):
        m = _TODO_RE.search(line)
        if m:
            tag = m.group(1).upper()
            body = m.group(2).strip().rstrip("*/").strip()
            if not body:
                body = line.strip()[:120]
            todos.append(TodoItem(file_path=file_path, line=idx, tag=tag, text=body[:240]))
    return todos


def _node_text(node: Any, source_bytes: bytes) -> str:
    return source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _make_symbol_id(file_path: str, name: str, parent: str | None = None, line: int = 1) -> str:
    qual = f"{parent}.{name}" if parent else name
    return f"{file_path}::{qual}@{line}"


# ---------------------------------------------------------------------------
# Tier 1: Python (Tree-sitter primary + stdlib ast fallback)
# ---------------------------------------------------------------------------

_PY_BRANCH_TYPES = frozenset(
    {
        "if_statement",
        "elif_clause",
        "for_statement",
        "while_statement",
        "except_clause",
        "conditional_expression",
        "boolean_operator",
        "case_clause",
        "list_comprehension",
        "dictionary_comprehension",
        "set_comprehension",
        "generator_expression",
    }
)


def _py_ts_complexity(node: Any) -> int:
    score = 1
    stack = [node]
    while stack:
        cur = stack.pop()
        if cur is not node and cur.type in ("function_definition", "class_definition"):
            continue
        if cur.type in _PY_BRANCH_TYPES:
            score += 1
        stack.extend(cur.children)
    return score


def _py_ts_calls(node: Any, source_bytes: bytes) -> list[str]:
    calls: list[str] = []
    seen: set[str] = set()
    stack = [node]
    while stack:
        cur = stack.pop()
        if cur is not node and cur.type in ("function_definition", "class_definition"):
            continue
        if cur.type == "call":
            fn_node = cur.child_by_field_name("function")
            if fn_node is not None:
                name = _node_text(fn_node, source_bytes).strip()
                if name and len(name) <= 80 and name not in seen:
                    seen.add(name)
                    calls.append(name)
        stack.extend(cur.children)
    return calls[:40]


def _py_ts_has_docstring(node: Any) -> bool:
    body = node.child_by_field_name("body")
    if body is None:
        return False
    for child in body.children:
        if child.type == "comment":
            continue
        if child.type == "expression_statement":
            for sub in child.children:
                if sub.type in ("string", "concatenated_string"):
                    return True
        break
    return False


def _parse_python_treesitter(file_path: str, text: str) -> ParsedFile:
    lang = _TS_LANGUAGES["python"]
    parser = _TS_PARSER_CLS(lang)
    src = text.encode("utf-8", errors="replace")
    tree = parser.parse(src)
    root = tree.root_node

    symbols: list[SymbolInfo] = []
    raw_imports: list[RawImport] = []

    def _visit_block(parent_node: Any, class_name: str | None = None) -> None:
        for child in parent_node.children:
            node = child
            if node.type == "decorated_definition":
                inner = next(
                    (c for c in node.children if c.type in ("function_definition", "class_definition")),
                    None,
                )
                if inner is None:
                    continue
                node = inner

            if node.type == "import_statement":
                line = node.start_point[0] + 1
                for sub in node.children:
                    if sub.type == "dotted_name":
                        mod = _node_text(sub, src).strip()
                        if mod:
                            raw_imports.append(RawImport(raw_specifier=mod, line=line))
                    elif sub.type == "aliased_import":
                        dn = sub.child_by_field_name("name")
                        if dn is not None:
                            mod = _node_text(dn, src).strip()
                            if mod:
                                raw_imports.append(RawImport(raw_specifier=mod, line=line))

            elif node.type == "import_from_statement":
                line = node.start_point[0] + 1
                mod_node = node.child_by_field_name("module_name")
                raw_mod = ""
                is_rel = False
                rel_level = 0
                if mod_node is not None:
                    if mod_node.type == "relative_import":
                        is_rel = True
                        prefix = next((c for c in mod_node.children if c.type == "import_prefix"), None)
                        dotted = next((c for c in mod_node.children if c.type == "dotted_name"), None)
                        if prefix is not None:
                            rel_level = _node_text(prefix, src).count(".")
                        raw_mod = _node_text(dotted, src).strip() if dotted is not None else ""
                    else:
                        raw_mod = _node_text(mod_node, src).strip()

                imported_names: list[str] = []
                seen_import_kw = False
                for sub in node.children:
                    if sub.type == "import":
                        seen_import_kw = True
                        continue
                    if not seen_import_kw:
                        continue
                    if sub.type == "dotted_name":
                        imported_names.append(_node_text(sub, src).strip())
                    elif sub.type == "aliased_import":
                        nm = sub.child_by_field_name("name")
                        if nm is not None:
                            imported_names.append(_node_text(nm, src).strip())
                    elif sub.type == "wildcard_import":
                        imported_names.append("*")

                specifier = ("." * rel_level) + raw_mod if is_rel else raw_mod
                if specifier:
                    raw_imports.append(
                        RawImport(
                            raw_specifier=specifier,
                            imported_names=imported_names,
                            line=line,
                            is_relative=is_rel,
                            relative_level=rel_level,
                        )
                    )

            elif node.type == "function_definition":
                name_node = node.child_by_field_name("name")
                if name_node is None:
                    continue
                name = _node_text(name_node, src).strip()
                is_async = any(c.type == "async" for c in node.children)
                kind = "method" if class_name else ("async_function" if is_async else "function")
                start_line = node.start_point[0] + 1
                end_line = node.end_point[0] + 1
                comp = _py_ts_complexity(node)
                symbols.append(
                    SymbolInfo(
                        id=_make_symbol_id(file_path, name, class_name, start_line),
                        name=name,
                        kind=kind,
                        file_path=file_path,
                        start_line=start_line,
                        end_line=end_line,
                        complexity=comp,
                        has_docstring=_py_ts_has_docstring(node),
                        exported=not name.startswith("_"),
                        parent=class_name,
                        calls=_py_ts_calls(node, src),
                        analysis_type="verified_static",
                    )
                )
                fn_body = node.child_by_field_name("body")
                if fn_body is not None:
                    _collect_nested_py_imports(fn_body, src, raw_imports)

            elif node.type == "class_definition":
                name_node = node.child_by_field_name("name")
                if name_node is None:
                    continue
                name = _node_text(name_node, src).strip()
                start_line = node.start_point[0] + 1
                end_line = node.end_point[0] + 1
                symbols.append(
                    SymbolInfo(
                        id=_make_symbol_id(file_path, name, class_name, start_line),
                        name=name,
                        kind="class",
                        file_path=file_path,
                        start_line=start_line,
                        end_line=end_line,
                        complexity=1,
                        has_docstring=_py_ts_has_docstring(node),
                        exported=not name.startswith("_"),
                        parent=class_name,
                        calls=[],
                        analysis_type="verified_static",
                    )
                )
                body = node.child_by_field_name("body")
                if body is not None:
                    _visit_block(body, class_name=name)

            elif node.type in ("if_statement", "try_statement", "with_statement"):
                # Capture conditional/try-except imports (common in Python)
                _collect_nested_py_imports(node, src, raw_imports)

    _visit_block(root, None)

    loc, blank, comment = _count_lines(text, "Python")
    sym_complexities = [s.complexity for s in symbols if s.kind != "class"]
    total_comp = sum(sym_complexities) if sym_complexities else (1 if loc > 0 else 0)
    max_comp = max(sym_complexities) if sym_complexities else total_comp
    has_main = bool(re.search(r'if\s+__name__\s*==\s*["\']__main__["\']', text))

    return ParsedFile(
        parser_engine="tree-sitter-python",
        loc=loc,
        blank_lines=blank,
        comment_lines=comment,
        complexity=total_comp,
        max_symbol_complexity=max_comp,
        symbols=symbols,
        raw_imports=raw_imports,
        todos=_extract_todos(file_path, text),
        has_main_guard=has_main,
    )


def _collect_nested_py_imports(node: Any, src: bytes, raw_imports: list[RawImport]) -> None:
    stack = list(node.children)
    while stack:
        cur = stack.pop()
        if cur.type in ("function_definition", "class_definition"):
            continue
        if cur.type == "import_statement":
            line = cur.start_point[0] + 1
            for sub in cur.children:
                if sub.type == "dotted_name":
                    mod = _node_text(sub, src).strip()
                    if mod:
                        raw_imports.append(RawImport(raw_specifier=mod, line=line))
                elif sub.type == "aliased_import":
                    dn = sub.child_by_field_name("name")
                    if dn is not None:
                        mod = _node_text(dn, src).strip()
                        if mod:
                            raw_imports.append(RawImport(raw_specifier=mod, line=line))
        elif cur.type == "import_from_statement":
            line = cur.start_point[0] + 1
            mod_node = cur.child_by_field_name("module_name")
            raw_mod = ""
            is_rel = False
            rel_level = 0
            if mod_node is not None:
                if mod_node.type == "relative_import":
                    is_rel = True
                    prefix = next((c for c in mod_node.children if c.type == "import_prefix"), None)
                    dotted = next((c for c in mod_node.children if c.type == "dotted_name"), None)
                    if prefix is not None:
                        rel_level = _node_text(prefix, src).count(".")
                    raw_mod = _node_text(dotted, src).strip() if dotted is not None else ""
                else:
                    raw_mod = _node_text(mod_node, src).strip()
            imported_names: list[str] = []
            seen_kw = False
            for sub in cur.children:
                if sub.type == "import":
                    seen_kw = True
                    continue
                if not seen_kw:
                    continue
                if sub.type == "dotted_name":
                    imported_names.append(_node_text(sub, src).strip())
                elif sub.type == "aliased_import":
                    nm = sub.child_by_field_name("name")
                    if nm is not None:
                        imported_names.append(_node_text(nm, src).strip())
            specifier = ("." * rel_level) + raw_mod if is_rel else raw_mod
            if specifier:
                raw_imports.append(
                    RawImport(
                        raw_specifier=specifier,
                        imported_names=imported_names,
                        line=line,
                        is_relative=is_rel,
                        relative_level=rel_level,
                    )
                )
        else:
            stack.extend(cur.children)


def _parse_python_stdlib_ast(file_path: str, text: str) -> ParsedFile:
    """Fallback Python parser using stdlib ast module."""
    loc, blank, comment = _count_lines(text, "Python")
    todos = _extract_todos(file_path, text)
    has_main = bool(re.search(r'if\s+__name__\s*==\s*["\']__main__["\']', text))
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return ParsedFile(
            parser_engine="python-ast",
            loc=loc,
            blank_lines=blank,
            comment_lines=comment,
            complexity=1 if loc > 0 else 0,
            max_symbol_complexity=1 if loc > 0 else 0,
            todos=todos,
            has_main_guard=has_main,
        )

    symbols: list[SymbolInfo] = []
    raw_imports: list[RawImport] = []

    def _ast_complexity(fn: ast.AST) -> int:
        score = 1
        for n in ast.walk(fn):
            if n is not fn and isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(
                n,
                (
                    ast.If,
                    ast.For,
                    ast.AsyncFor,
                    ast.While,
                    ast.ExceptHandler,
                    ast.IfExp,
                    ast.comprehension,
                ),
            ):
                score += 1
            elif isinstance(n, ast.BoolOp):
                score += max(1, len(n.values) - 1)
            elif hasattr(ast, "match_case") and isinstance(n, ast.match_case):
                score += 1
        return score

    def _ast_calls(fn: ast.AST) -> list[str]:
        calls: list[str] = []
        seen: set[str] = set()
        for n in ast.walk(fn):
            if isinstance(n, ast.Call):
                name = ""
                if isinstance(n.func, ast.Name):
                    name = n.func.id
                elif isinstance(n.func, ast.Attribute):
                    name = n.func.attr
                if name and name not in seen:
                    seen.add(name)
                    calls.append(name)
        return calls[:40]

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                raw_imports.append(RawImport(raw_specifier=alias.name, line=node.lineno))
        elif isinstance(node, ast.ImportFrom):
            level = node.level or 0
            mod = node.module or ""
            spec = ("." * level) + mod
            if spec:
                raw_imports.append(
                    RawImport(
                        raw_specifier=spec,
                        imported_names=[a.name for a in node.names],
                        line=node.lineno,
                        is_relative=level > 0,
                        relative_level=level,
                    )
                )

    def _walk_body(stmts: list[ast.stmt], class_name: str | None = None) -> None:
        for node in stmts:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "method" if class_name else ("async_function" if isinstance(node, ast.AsyncFunctionDef) else "function")
                symbols.append(
                    SymbolInfo(
                        id=_make_symbol_id(file_path, node.name, class_name, node.lineno),
                        name=node.name,
                        kind=kind,
                        file_path=file_path,
                        start_line=node.lineno,
                        end_line=getattr(node, "end_lineno", node.lineno) or node.lineno,
                        complexity=_ast_complexity(node),
                        has_docstring=bool(ast.get_docstring(node)),
                        exported=not node.name.startswith("_"),
                        parent=class_name,
                        calls=_ast_calls(node),
                        analysis_type="verified_static",
                    )
                )
            elif isinstance(node, ast.ClassDef):
                symbols.append(
                    SymbolInfo(
                        id=_make_symbol_id(file_path, node.name, class_name, node.lineno),
                        name=node.name,
                        kind="class",
                        file_path=file_path,
                        start_line=node.lineno,
                        end_line=getattr(node, "end_lineno", node.lineno) or node.lineno,
                        complexity=1,
                        has_docstring=bool(ast.get_docstring(node)),
                        exported=not node.name.startswith("_"),
                        parent=class_name,
                        calls=[],
                        analysis_type="verified_static",
                    )
                )
                _walk_body(node.body, class_name=node.name)

    _walk_body(tree.body)
    sym_complexities = [s.complexity for s in symbols if s.kind != "class"]
    total_comp = sum(sym_complexities) if sym_complexities else (1 if loc > 0 else 0)
    max_comp = max(sym_complexities) if sym_complexities else total_comp
    return ParsedFile(
        parser_engine="python-ast",
        loc=loc,
        blank_lines=blank,
        comment_lines=comment,
        complexity=total_comp,
        max_symbol_complexity=max_comp,
        symbols=symbols,
        raw_imports=raw_imports,
        todos=todos,
        has_main_guard=has_main,
    )


# ---------------------------------------------------------------------------
# Tier 1: JavaScript / TypeScript / JSX / TSX (Tree-sitter)
# ---------------------------------------------------------------------------

_JS_BRANCH_TYPES = frozenset(
    {
        "if_statement",
        "for_statement",
        "for_in_statement",
        "while_statement",
        "do_statement",
        "switch_case",
        "catch_clause",
        "ternary_expression",
    }
)


def _js_ts_complexity(node: Any, src: bytes) -> int:
    score = 1
    stack = [node]
    while stack:
        cur = stack.pop()
        if cur is not node and cur.type in (
            "function_declaration",
            "function_expression",
            "arrow_function",
            "method_definition",
            "class_declaration",
        ):
            continue
        if cur.type in _JS_BRANCH_TYPES:
            score += 1
        elif cur.type == "binary_expression":
            op = cur.child_by_field_name("operator")
            if op is not None and _node_text(op, src) in ("&&", "||", "??"):
                score += 1
        stack.extend(cur.children)
    return score


def _js_ts_contains_jsx(node: Any) -> bool:
    stack = [node]
    while stack:
        cur = stack.pop()
        if cur.type in ("jsx_element", "jsx_self_closing_element", "jsx_fragment"):
            return True
        stack.extend(cur.children)
    return False


def _js_ts_calls(node: Any, src: bytes) -> list[str]:
    calls: list[str] = []
    seen: set[str] = set()
    stack = [node]
    while stack:
        cur = stack.pop()
        if cur is not node and cur.type in (
            "function_declaration",
            "function_expression",
            "arrow_function",
            "method_definition",
            "class_declaration",
        ):
            continue
        if cur.type == "call_expression":
            fn_node = cur.child_by_field_name("function")
            if fn_node is not None:
                name = _node_text(fn_node, src).strip()
                if name and len(name) <= 80 and name not in seen and name not in ("require", "import"):
                    seen.add(name)
                    calls.append(name)
        stack.extend(cur.children)
    return calls[:40]


def _js_string_value(node: Any, src: bytes) -> str:
    raw = _node_text(node, src).strip()
    if len(raw) >= 2 and raw[0] in ("'", '"', "`") and raw[-1] == raw[0]:
        return raw[1:-1]
    return raw


def _has_preceding_jsdoc(lines: list[str], start_line: int) -> bool:
    """Check lines immediately above start_line (1-indexed) for a /** ... */ JSDoc comment."""
    idx = start_line - 2
    while idx >= 0 and not lines[idx].strip():
        idx -= 1
    if idx < 0:
        return False
    if "*/" not in lines[idx] and not lines[idx].strip().startswith("//"):
        return False
    # Scan upward up to 15 lines for /**
    for j in range(idx, max(-1, idx - 15), -1):
        s = lines[j].strip()
        if s.startswith("/**"):
            return True
        if s.startswith("/*") and not s.startswith("/**"):
            return False
        if not s.startswith(("*", "//")) and "*/" not in s:
            break
    return False


def _extract_js_import_names(import_node: Any, src: bytes) -> list[str]:
    names: list[str] = []
    stack = [import_node]
    while stack:
        cur = stack.pop()
        if cur.type == "import_specifier":
            nm = cur.child_by_field_name("name")
            if nm is not None:
                names.append(_node_text(nm, src).strip())
        elif cur.type == "export_specifier":
            nm = cur.child_by_field_name("name")
            if nm is not None:
                names.append(_node_text(nm, src).strip())
        elif cur.type == "namespace_import":
            names.append("*")
        elif cur.type == "import_clause":
            for c in cur.children:
                if c.type == "identifier":
                    names.append(_node_text(c, src).strip())
                else:
                    stack.append(c)
        else:
            stack.extend(cur.children)
    return list(dict.fromkeys(names))


def _parse_js_ts_treesitter(file_path: str, text: str, language: str) -> ParsedFile:
    ext = PurePosixPath(file_path).suffix.lower()
    if ext == ".tsx":
        grammar_key = "tsx"
        engine_name = "tree-sitter-tsx"
    elif ext in (".ts", ".mts", ".cts"):
        grammar_key = "typescript"
        engine_name = "tree-sitter-typescript"
    else:
        grammar_key = "javascript"
        engine_name = "tree-sitter-javascript"

    lang_obj = _TS_LANGUAGES.get(grammar_key) or _TS_LANGUAGES.get("javascript")
    if lang_obj is None or _TS_PARSER_CLS is None:
        return _parse_tier2_regex(file_path, text, language)

    parser = _TS_PARSER_CLS(lang_obj)
    src = text.encode("utf-8", errors="replace")
    tree = parser.parse(src)
    root = tree.root_node
    lines = text.splitlines()

    symbols: list[SymbolInfo] = []
    raw_imports: list[RawImport] = []

    # Collect imports, require(), and dynamic import() across entire AST
    def _scan_imports(node: Any) -> None:
        stack = [node]
        while stack:
            cur = stack.pop()
            if cur.type == "import_statement":
                source_node = cur.child_by_field_name("source")
                if source_node is not None:
                    spec = _js_string_value(source_node, src)
                    if spec:
                        raw_imports.append(
                            RawImport(
                                raw_specifier=spec,
                                imported_names=_extract_js_import_names(cur, src),
                                line=cur.start_point[0] + 1,
                                is_relative=spec.startswith("."),
                                analysis_type="verified_static",
                            )
                        )
                continue
            if cur.type == "export_statement":
                source_node = cur.child_by_field_name("source")
                if source_node is not None:
                    spec = _js_string_value(source_node, src)
                    if spec:
                        raw_imports.append(
                            RawImport(
                                raw_specifier=spec,
                                imported_names=_extract_js_import_names(cur, src),
                                line=cur.start_point[0] + 1,
                                is_relative=spec.startswith("."),
                                analysis_type="verified_static",
                            )
                        )
            if cur.type == "call_expression":
                fn_node = cur.child_by_field_name("function")
                args_node = cur.child_by_field_name("arguments")
                if fn_node is not None and args_node is not None:
                    fn_txt = _node_text(fn_node, src).strip()
                    named_args = getattr(args_node, "named_children", [])
                    first_arg = named_args[0] if named_args else None
                    first_str = first_arg if (first_arg is not None and first_arg.type == "string") else None
                    if fn_txt == "require" and first_str is not None:
                        spec = _js_string_value(first_str, src)
                        if spec:
                            raw_imports.append(
                                RawImport(
                                    raw_specifier=spec,
                                    line=cur.start_point[0] + 1,
                                    is_relative=spec.startswith("."),
                                    analysis_type="verified_static",
                                )
                            )
                    elif fn_node.type == "import" or fn_txt == "import":
                        if first_str is not None:
                            spec = _js_string_value(first_str, src)
                            if spec:
                                raw_imports.append(
                                    RawImport(
                                        raw_specifier=spec,
                                        line=cur.start_point[0] + 1,
                                        is_relative=spec.startswith("."),
                                        is_dynamic=True,
                                        analysis_type="heuristic",
                                    )
                                )
                        elif first_arg is not None:
                            expr_txt = _node_text(first_arg, src).strip()[:80]
                            raw_imports.append(
                                RawImport(
                                    raw_specifier=f"<dynamic:{expr_txt}>",
                                    line=cur.start_point[0] + 1,
                                    is_relative=False,
                                    is_dynamic=True,
                                    analysis_type="heuristic",
                                )
                            )
            stack.extend(cur.children)

    _scan_imports(root)

    # Walk top-level statements and exports for symbols
    def _handle_decl(node: Any, exported: bool, doc_line_anchor: int) -> None:
        if node.type in ("function_declaration", "generator_function_declaration"):
            name_node = node.child_by_field_name("name")
            if name_node is None:
                return
            name = _node_text(name_node, src).strip()
            is_async = any(c.type == "async" for c in node.children)
            is_comp = bool(name) and name[0].isupper() and _js_ts_contains_jsx(node)
            kind = "component" if is_comp else ("async_function" if is_async else "function")
            start_line = node.start_point[0] + 1
            symbols.append(
                SymbolInfo(
                    id=_make_symbol_id(file_path, name, None, start_line),
                    name=name,
                    kind=kind,
                    file_path=file_path,
                    start_line=start_line,
                    end_line=node.end_point[0] + 1,
                    complexity=_js_ts_complexity(node, src),
                    has_docstring=_has_preceding_jsdoc(lines, doc_line_anchor),
                    exported=exported,
                    calls=_js_ts_calls(node, src),
                    analysis_type="verified_static",
                )
            )
        elif node.type in ("lexical_declaration", "variable_declaration"):
            for child in node.children:
                if child.type != "variable_declarator":
                    continue
                name_node = child.child_by_field_name("name")
                val_node = child.child_by_field_name("value")
                if name_node is None or val_node is None or name_node.type != "identifier":
                    continue
                name = _node_text(name_node, src).strip()
                if val_node.type in ("arrow_function", "function_expression"):
                    is_async = any(c.type == "async" for c in val_node.children)
                    is_comp = bool(name) and name[0].isupper() and _js_ts_contains_jsx(val_node)
                    kind = "component" if is_comp else ("async_function" if is_async else "function")
                    start_line = child.start_point[0] + 1
                    symbols.append(
                        SymbolInfo(
                            id=_make_symbol_id(file_path, name, None, start_line),
                            name=name,
                            kind=kind,
                            file_path=file_path,
                            start_line=start_line,
                            end_line=val_node.end_point[0] + 1,
                            complexity=_js_ts_complexity(val_node, src),
                            has_docstring=_has_preceding_jsdoc(lines, doc_line_anchor),
                            exported=exported,
                            calls=_js_ts_calls(val_node, src),
                            analysis_type="verified_static",
                        )
                    )
        elif node.type in ("class_declaration", "abstract_class_declaration"):
            name_node = node.child_by_field_name("name")
            if name_node is None:
                return
            cls_name = _node_text(name_node, src).strip()
            start_line = node.start_point[0] + 1
            symbols.append(
                SymbolInfo(
                    id=_make_symbol_id(file_path, cls_name, None, start_line),
                    name=cls_name,
                    kind="class",
                    file_path=file_path,
                    start_line=start_line,
                    end_line=node.end_point[0] + 1,
                    complexity=1,
                    has_docstring=_has_preceding_jsdoc(lines, doc_line_anchor),
                    exported=exported,
                    calls=[],
                    analysis_type="verified_static",
                )
            )
            body = node.child_by_field_name("body")
            if body is not None:
                for member in body.children:
                    if member.type == "method_definition":
                        m_name_node = member.child_by_field_name("name")
                        if m_name_node is None:
                            continue
                        m_name = _node_text(m_name_node, src).strip()
                        m_start = member.start_point[0] + 1
                        symbols.append(
                            SymbolInfo(
                                id=_make_symbol_id(file_path, m_name, cls_name, m_start),
                                name=m_name,
                                kind="method",
                                file_path=file_path,
                                start_line=m_start,
                                end_line=member.end_point[0] + 1,
                                complexity=_js_ts_complexity(member, src),
                                has_docstring=_has_preceding_jsdoc(lines, m_start),
                                exported=exported and not m_name.startswith("_"),
                                parent=cls_name,
                                calls=_js_ts_calls(member, src),
                                analysis_type="verified_static",
                            )
                        )
        elif node.type == "interface_declaration":
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                name = _node_text(name_node, src).strip()
                start_line = node.start_point[0] + 1
                symbols.append(
                    SymbolInfo(
                        id=_make_symbol_id(file_path, name, None, start_line),
                        name=name,
                        kind="interface",
                        file_path=file_path,
                        start_line=start_line,
                        end_line=node.end_point[0] + 1,
                        complexity=1,
                        has_docstring=_has_preceding_jsdoc(lines, doc_line_anchor),
                        exported=exported,
                        analysis_type="verified_static",
                    )
                )
        elif node.type == "type_alias_declaration":
            name_node = node.child_by_field_name("name")
            if name_node is not None:
                name = _node_text(name_node, src).strip()
                start_line = node.start_point[0] + 1
                symbols.append(
                    SymbolInfo(
                        id=_make_symbol_id(file_path, name, None, start_line),
                        name=name,
                        kind="type",
                        file_path=file_path,
                        start_line=start_line,
                        end_line=node.end_point[0] + 1,
                        complexity=1,
                        has_docstring=_has_preceding_jsdoc(lines, doc_line_anchor),
                        exported=exported,
                        analysis_type="verified_static",
                    )
                )

    for child in root.children:
        if child.type == "export_statement":
            anchor = child.start_point[0] + 1
            for sub in child.children:
                _handle_decl(sub, exported=True, doc_line_anchor=anchor)
        else:
            _handle_decl(child, exported=False, doc_line_anchor=child.start_point[0] + 1)

    loc, blank, comment = _count_lines(text, language)
    sym_complexities = [s.complexity for s in symbols if s.kind not in ("class", "interface", "type")]
    total_comp = sum(sym_complexities) if sym_complexities else (1 if loc > 0 else 0)
    max_comp = max(sym_complexities) if sym_complexities else total_comp

    return ParsedFile(
        parser_engine=engine_name,
        loc=loc,
        blank_lines=blank,
        comment_lines=comment,
        complexity=total_comp,
        max_symbol_complexity=max_comp,
        symbols=symbols,
        raw_imports=raw_imports,
        todos=_extract_todos(file_path, text),
        has_main_guard=False,
    )


# ---------------------------------------------------------------------------
# Tier 2: Structural regex parsers for Go, Rust, Java, C, C++
# ---------------------------------------------------------------------------

_TIER2_BRANCH_RE = re.compile(r"\b(if|else\s+if|for|while|case|catch|match)\b|&&|\|\|")


def _parse_tier2_regex(file_path: str, text: str, language: str) -> ParsedFile:
    lines = text.splitlines()
    symbols: list[SymbolInfo] = []
    raw_imports: list[RawImport] = []

    if language == "Go":
        in_import_block = False
        for idx, line in enumerate(lines, start=1):
            s = line.strip()
            if s.startswith("import ("):
                in_import_block = True
                continue
            if in_import_block:
                if s.startswith(")"):
                    in_import_block = False
                    continue
                m_imp = re.search(r'"([^"]+)"', s)
                if m_imp:
                    raw_imports.append(
                        RawImport(raw_specifier=m_imp.group(1), line=idx, analysis_type="tier2_structural")
                    )
                continue
            m_single = re.match(r'^import\s+(?:[A-Za-z0-9_.]+\s+)?"([^"]+)"', s)
            if m_single:
                raw_imports.append(
                    RawImport(raw_specifier=m_single.group(1), line=idx, analysis_type="tier2_structural")
                )
            m_fn = re.match(r"^func\s+(?:\([^)]+\)\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(", s)
            if m_fn:
                name = m_fn.group(1)
                symbols.append(
                    SymbolInfo(
                        id=_make_symbol_id(file_path, name, None, idx),
                        name=name,
                        kind="function",
                        file_path=file_path,
                        start_line=idx,
                        end_line=idx,
                        complexity=1,
                        has_docstring=idx > 1 and lines[idx - 2].strip().startswith("//"),
                        exported=name[0].isupper(),
                        analysis_type="tier2_structural",
                    )
                )
            m_type = re.match(r"^type\s+([A-Za-z_][A-Za-z0-9_]*)\s+(struct|interface)\b", s)
            if m_type:
                name, tkind = m_type.group(1), m_type.group(2)
                symbols.append(
                    SymbolInfo(
                        id=_make_symbol_id(file_path, name, None, idx),
                        name=name,
                        kind="struct" if tkind == "struct" else "interface",
                        file_path=file_path,
                        start_line=idx,
                        end_line=idx,
                        complexity=1,
                        has_docstring=idx > 1 and lines[idx - 2].strip().startswith("//"),
                        exported=name[0].isupper(),
                        analysis_type="tier2_structural",
                    )
                )

    elif language == "Rust":
        for idx, line in enumerate(lines, start=1):
            s = line.strip()
            m_use = re.match(r"^(?:pub\s+)?use\s+([A-Za-z0-9_:]+)", s)
            if m_use:
                spec = m_use.group(1)
                raw_imports.append(
                    RawImport(
                        raw_specifier=spec,
                        line=idx,
                        is_relative=spec.startswith(("crate::", "self::", "super::")),
                        analysis_type="tier2_structural",
                    )
                )
            m_fn = re.match(r"^(pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*[<(]", s)
            if m_fn:
                pub_kw, name = m_fn.group(1), m_fn.group(2)
                is_async = "async fn" in s
                symbols.append(
                    SymbolInfo(
                        id=_make_symbol_id(file_path, name, None, idx),
                        name=name,
                        kind="async_function" if is_async else "function",
                        file_path=file_path,
                        start_line=idx,
                        end_line=idx,
                        complexity=1,
                        has_docstring=idx > 1 and lines[idx - 2].strip().startswith("///"),
                        exported=bool(pub_kw),
                        analysis_type="tier2_structural",
                    )
                )
            m_st = re.match(r"^(pub(?:\([^)]*\))?\s+)?(struct|trait|enum)\s+([A-Za-z_][A-Za-z0-9_]*)", s)
            if m_st:
                pub_kw, tkind, name = m_st.group(1), m_st.group(2), m_st.group(3)
                symbols.append(
                    SymbolInfo(
                        id=_make_symbol_id(file_path, name, None, idx),
                        name=name,
                        kind="interface" if tkind == "trait" else "struct",
                        file_path=file_path,
                        start_line=idx,
                        end_line=idx,
                        complexity=1,
                        has_docstring=idx > 1 and lines[idx - 2].strip().startswith("///"),
                        exported=bool(pub_kw),
                        analysis_type="tier2_structural",
                    )
                )

    elif language == "Java":
        for idx, line in enumerate(lines, start=1):
            s = line.strip()
            m_imp = re.match(r"^import\s+(?:static\s+)?([A-Za-z0-9_.*]+)\s*;", s)
            if m_imp:
                raw_imports.append(
                    RawImport(raw_specifier=m_imp.group(1), line=idx, analysis_type="tier2_structural")
                )
            m_cls = re.match(r"^(?:public|protected|private)?\s*(?:abstract|final)?\s*(class|interface|record|enum)\s+([A-Za-z_][A-Za-z0-9_]*)", s)
            if m_cls:
                kind_kw, name = m_cls.group(1), m_cls.group(2)
                symbols.append(
                    SymbolInfo(
                        id=_make_symbol_id(file_path, name, None, idx),
                        name=name,
                        kind="interface" if kind_kw == "interface" else "class",
                        file_path=file_path,
                        start_line=idx,
                        end_line=idx,
                        complexity=1,
                        has_docstring=_has_preceding_jsdoc(lines, idx),
                        exported="public" in s,
                        analysis_type="tier2_structural",
                    )
                )
            if len(s) <= 512:
                m_meth = re.match(
                    r"^(?:public|protected|private)\s+(?:static\s+)?(?:final\s+)?[A-Za-z0-9_<>\[\],?]+\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*(?:throws\s+[A-Za-z0-9_., ]+)?\{?",
                    s,
                )
            else:
                m_meth = None
            if m_meth and not s.startswith(("if ", "for ", "while ", "switch ", "return ")):
                name = m_meth.group(1)
                if name not in ("if", "for", "while", "switch", "catch"):
                    symbols.append(
                        SymbolInfo(
                            id=_make_symbol_id(file_path, name, None, idx),
                            name=name,
                            kind="method",
                            file_path=file_path,
                            start_line=idx,
                            end_line=idx,
                            complexity=1,
                            has_docstring=_has_preceding_jsdoc(lines, idx),
                            exported=s.startswith("public"),
                            analysis_type="tier2_structural",
                        )
                    )

    elif language in ("C", "C++"):
        for idx, line in enumerate(lines, start=1):
            s = line.strip()
            m_inc = re.match(r'^#include\s+([<"])([^>"]+)[>"]', s)
            if m_inc:
                delim, spec = m_inc.group(1), m_inc.group(2)
                raw_imports.append(
                    RawImport(
                        raw_specifier=spec,
                        line=idx,
                        is_relative=(delim == '"'),
                        analysis_type="tier2_structural",
                    )
                )
            m_cls = re.match(r"^(?:class|struct)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?::|\{)", s)
            if m_cls:
                name = m_cls.group(1)
                symbols.append(
                    SymbolInfo(
                        id=_make_symbol_id(file_path, name, None, idx),
                        name=name,
                        kind="struct" if s.startswith("struct") else "class",
                        file_path=file_path,
                        start_line=idx,
                        end_line=idx,
                        complexity=1,
                        exported=True,
                        analysis_type="tier2_structural",
                    )
                )
            if len(s) <= 512:
                m_fn = re.match(
                    r"^(?:static\s+|inline\s+|virtual\s+)?(?:const\s+)?[A-Za-z_][A-Za-z0-9_:*&<>]*\s+([A-Za-z_][A-Za-z0-9_]*)\s*\([^;]*\)\s*(?:const\s*)?\{",
                    s,
                )
            else:
                m_fn = None
            if m_fn:
                name = m_fn.group(1)
                if name not in ("if", "for", "while", "switch", "catch", "else"):
                    symbols.append(
                        SymbolInfo(
                            id=_make_symbol_id(file_path, name, None, idx),
                            name=name,
                            kind="function",
                            file_path=file_path,
                            start_line=idx,
                            end_line=idx,
                            complexity=1,
                            exported=not s.startswith("static"),
                            analysis_type="tier2_structural",
                        )
                    )

    loc, blank, comment = _count_lines(text, language)
    code_only = "\n".join(
        line.split("//", 1)[0] for line in lines if not line.strip().startswith(("//", "*", "/*"))
    )
    branch_count = len(_TIER2_BRANCH_RE.findall(code_only))
    total_comp = max(1, branch_count + 1) if loc > 0 else 0
    fn_count = max(1, sum(1 for sym in symbols if sym.kind in ("function", "method")))
    est_max_sym_comp = max(1, round(total_comp / fn_count)) if symbols else 0
    return ParsedFile(
        parser_engine="tier2-regex",
        loc=loc,
        blank_lines=blank,
        comment_lines=comment,
        complexity=total_comp,
        max_symbol_complexity=est_max_sym_comp,
        symbols=symbols,
        raw_imports=raw_imports,
        todos=_extract_todos(file_path, text),
        has_main_guard=any(s.name == "main" for s in symbols),
    )


def parse_file(file_path: str, text: str, language: str, tier: str) -> ParsedFile:
    """Dispatch parsing to the appropriate Tier 1 or Tier 2 engine."""
    if language == "Python":
        if "python" in _TS_LANGUAGES and _TS_PARSER_CLS is not None:
            return _parse_python_treesitter(file_path, text)
        return _parse_python_stdlib_ast(file_path, text)

    if language in ("JavaScript", "TypeScript"):
        return _parse_js_ts_treesitter(file_path, text, language)

    if tier == "tier2_structural":
        return _parse_tier2_regex(file_path, text, language)

    loc, blank, comment = _count_lines(text, language)
    return ParsedFile(
        parser_engine="metadata",
        loc=loc,
        blank_lines=blank,
        comment_lines=comment,
        complexity=0,
        max_symbol_complexity=0,
        todos=_extract_todos(file_path, text),
    )
