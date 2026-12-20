"""Multi-language semantic skeleton adapter (TypeScript / Rust / Go / C).

Isomorphic to Python's ``adapter.py``: reads host source only, parses with
tree-sitter, extracts function/method signatures, call dependencies, effect
clues and doc comments, and emits the same ``FunctionDraft`` / ``ProjectDraft``
so that ``query`` / ``semantic_ir`` can be reused.

Boundary: only skeletons (drafts) objectively derivable from source are emitted
here; no behavioral conclusions are guessed. Semantics such as contracts and
pre/postconditions are enriched by an upper-layer LLM (interface stub only,
not implemented here).

tree-sitter is an optional dependency: importing this module does not require
it, and a clear error is raised when it is missing.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Iterable

from .adapter import FunctionDraft, ProjectDraft
from .crosslang import HostLanguage


# Per-language call/effect heuristics, keeping the same vocabulary as the Python adapter.
_EFFECT_HINTS: dict[str, tuple[str, ...]] = {
    "network": (
        "fetch", "http", "request", "axios", "reqwest", "client", "invoke",
        "openai", "create", "chat", "completion", "get", "post",
    ),
    "database": ("execute", "query", "commit", "session", "sql", "db", "cursor"),
    "read_file": ("readfile", "read_text", "readfile", "load", "readfile"),
    "write_file": ("writefile", "write_text", "write", "save", "mkdir", "unlink"),
    "cache": ("cache", "redis", "memo", "setex", "hset"),
    "raise": ("throw", "panic", "raise", "unwrap"),
}

_SUFFIXES: dict[str, HostLanguage] = {
    ".ts": HostLanguage.TYPESCRIPT,
    ".tsx": HostLanguage.TYPESCRIPT,
    ".rs": HostLanguage.RUST,
    ".go": HostLanguage.GO,
    ".c": HostLanguage.C,
    ".h": HostLanguage.C,
}


def language_for_suffix(suffix: str) -> HostLanguage | None:
    """Infer the host language from a file suffix; return None if unknown."""
    return _SUFFIXES.get(suffix.lower())


def _ts_language(host: HostLanguage) -> Any:
    """Load a tree-sitter Language object; raise a clear error when the dependency is missing."""
    try:
        import tree_sitter as ts
        if host == HostLanguage.TYPESCRIPT:
            import tree_sitter_typescript as grammar
            return ts.Language(grammar.language_typescript())
        if host == HostLanguage.RUST:
            import tree_sitter_rust as grammar
            return ts.Language(grammar.language())
        if host == HostLanguage.GO:
            import tree_sitter_go as grammar
            return ts.Language(grammar.language())
        if host == HostLanguage.C:
            import tree_sitter_c as grammar
            return ts.Language(grammar.language())
    except ImportError as exc:  # pragma: no cover - missing-dependency path is not exercised in tests
        raise RuntimeError(
            f"tree-sitter support for {host.value} is not installed; "
            "install ailang[multilang] or the tree-sitter grammar packages"
        ) from exc
    raise ValueError(f"unsupported host language for parsing: {host}")


def _walk(node: Any) -> Iterable[Any]:
    yield node
    for child in node.children:
        yield from _walk(child)


def _field(node: Any, name: str) -> Any | None:
    return node.child_by_field_name(name)


def _text(node: Any) -> str:
    return node.text.decode("utf-8", errors="replace") if node is not None else ""


def _callee_name(node: Any, source: bytes) -> str:
    """Reconstruct a readable callee name from a call_expression (including namespace chains)."""
    func = _field(node, "function")
    if func is None:
        return ""
    # The "function" field is usually an identifier / scoped_identifier /
    # selector_expression / member_expression.
    return _text(func).strip()


def _infer_effects(node: Any, source: bytes) -> tuple[str, ...]:
    found: set[str] = set()
    for sub in _walk(node):
        if sub.type in ("call_expression", "raise_statement", "throw_statement"):
            name = _callee_name(sub, source).lower()
            for effect, hints in _EFFECT_HINTS.items():
                if any(h in name for h in hints):
                    found.add(effect)
    return tuple(sorted(found))


def _dependencies(node: Any, source: bytes) -> tuple[str, ...]:
    deps: set[str] = set()
    for sub in _walk(node):
        if sub.type == "call_expression":
            name = _callee_name(sub, source)
            if name and name not in deps:
                deps.add(name)
    return tuple(sorted(deps))


def _params_of(node: Any, source: bytes, host: HostLanguage) -> tuple[str, ...]:
    params_node = _field(node, "parameters")
    if params_node is None:
        return ()
    # Parameter nodes: TS required_parameter/optional_parameter, Rust parameter,
    # Go parameter_declaration.
    wanted = ("required_parameter", "optional_parameter", "parameter", "parameter_declaration")
    out: list[str] = []
    for sub in params_node.named_children:
        if sub.type not in wanted:
            continue
        if host == HostLanguage.GO:
            name = _field(sub, "name")
        else:
            name = _field(sub, "pattern")
        if name is not None:
            out.append(_text(name).strip())
    return tuple(out)


def _params_of_c(node: Any, source: bytes) -> tuple[str, ...]:
    """C parameters live in function_declarator.parameters; the declarator may nest pointer_declarator."""
    declarator = _field(node, "declarator")
    if declarator is None:
        return ()
    params_node = _field(declarator, "parameters")
    if params_node is None:
        return ()
    out: list[str] = []
    for sub in params_node.named_children:
        if sub.type != "parameter_declaration":
            continue
        decl = _field(sub, "declarator")
        # Inside pointer_declarator / array_declarator the inner node is still an identifier.
        while decl is not None and decl.type in ("pointer_declarator", "array_declarator"):
            decl = _field(decl, "declarator")
        if decl is not None:
            out.append(_text(decl).strip())
        elif sub.named_children:
            # For bare types (e.g. void) or named struct parameters, fall back to the last identifier.
            ids = [n for n in _walk(sub) if n.type == "identifier"]
            if ids:
                out.append(_text(ids[-1]).strip())
    if out and out[0] == "void":  # f(void) means no parameters
        return ()
    return tuple(out)


def _fn_name_c(node: Any) -> str:
    declarator = _field(node, "declarator")
    while declarator is not None and declarator.type != "function_declarator":
        declarator = _field(declarator, "declarator")
    if declarator is None:
        return ""
    inner = _field(declarator, "declarator")
    return _text(inner).strip() if inner is not None else ""


def _docstring(lines: list[str], line0: int, host: HostLanguage) -> str:
    """Use the line comment above a function declaration as its docstring (conservative: the immediately preceding line only)."""
    if line0 <= 0:
        return ""
    prev = lines[line0 - 1].strip()
    markers = {
        HostLanguage.TYPESCRIPT: ("/**", "//"),
        HostLanguage.RUST: ("///", "//"),
        HostLanguage.GO: ("//",),
        HostLanguage.C: ("///", "/**", "//"),
    }[host]
    for marker in markers:
        if prev.startswith(marker):
            text = prev[len(marker):].strip().rstrip("*/").strip()
            if host == HostLanguage.TYPESCRIPT and marker == "/**":
                text = prev[3:].rstrip("*/").strip()
            return text
    return ""


def _fn_nodes(root: Any, host: HostLanguage) -> list[Any]:
    """Find function declaration nodes; TS additionally supports arrow function assignments."""
    wanted = {
        HostLanguage.TYPESCRIPT: ("function_declaration",),
        HostLanguage.RUST: ("function_item",),
        HostLanguage.GO: ("function_declaration",),
        HostLanguage.C: ("function_definition",),
    }[host]
    nodes = [n for n in _walk(root) if n.type in wanted]
    if host == HostLanguage.TYPESCRIPT:
        # const f = async (x) => { ... } / const f = (x) => { ... }
        for var in _walk(root):
            if var.type != "variable_declarator":
                continue
            value = _field(var, "value")
            if value is None or value.type != "arrow_function":
                continue
            name = _field(var, "name")
            if name is not None:
                nodes.append(value)
    return nodes


def _fn_name(node: Any, host: HostLanguage) -> str:
    if host == HostLanguage.C:
        return _fn_name_c(node)
    if node.type == "arrow_function":
        parent = node.parent
        name = _field(parent, "name") if parent is not None else None
        return _text(name).strip() if name is not None else ""
    return _text(_field(node, "name")).strip()


def parse_source(source: str, host: HostLanguage, origin: str = "") -> list[FunctionDraft]:
    """Parse a single source file's text and return a list of semantic drafts."""
    import tree_sitter as ts

    lang = _ts_language(host)
    parser = ts.Parser(lang)
    tree = parser.parse(source.encode("utf-8"))
    lines = source.splitlines()
    drafts: list[FunctionDraft] = []
    for node in _fn_nodes(tree.root_node, host):
        name = _fn_name(node, host)
        if not name:
            continue
        body = _field(node, "body")
        if host == HostLanguage.C:
            params = _params_of_c(node, source.encode("utf-8"))
        else:
            params = _params_of(node, source.encode("utf-8"), host)
        deps = _dependencies(body, source.encode("utf-8")) if body is not None else ()
        effects = _infer_effects(body, source.encode("utf-8")) if body is not None else ()
        drafts.append(
            FunctionDraft(
                name=name,
                params=params,
                dependencies=deps,
                effects=effects,
                docstring=_docstring(lines, node.start_point.row, host),
                origin=origin,
                line=node.start_point.row + 1,
            )
        )
    return drafts


def parse_project(root: str | Path, host: HostLanguage, *, max_files: int = 500) -> ProjectDraft:
    """Parse all source files of the given language under a directory and merge them into a ProjectDraft."""
    root_path = Path(root).resolve()
    if not root_path.is_dir():
        raise ValueError(f"not a directory: {root_path}")

    suffixes = {
        HostLanguage.TYPESCRIPT: (".ts", ".tsx"),
        HostLanguage.RUST: (".rs",),
        HostLanguage.GO: (".go",),
        HostLanguage.C: (".c", ".h"),
    }[host]
    skip_dirs = {".venv", "venv", "__pycache__", ".git", "node_modules", "target", "dist", "build"}
    files = sorted(
        p for p in root_path.rglob("*")
        if p.suffix.lower() in suffixes and not any(part in skip_dirs or part.startswith(".") for part in p.parts)
    )
    functions: list[FunctionDraft] = []
    errors: list[str] = []
    scanned = 0
    for path in files:
        if scanned >= max_files:
            break
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
            functions.extend(parse_source(source, host, str(path.relative_to(root_path)).replace("\\", "/")))
        except (OSError, RuntimeError) as exc:
            errors.append(f"{path.relative_to(root_path)}: {exc}")
            continue
        scanned += 1
    return ProjectDraft(
        root=str(root_path),
        functions=tuple(functions),
        files_scanned=scanned,
        parse_errors=tuple(errors),
    )


# Extension point for LLM contract enrichment: defines the protocol only, left
# unimplemented for future integration.
class ContractEnricher:
    """Interface for handing semantic skeletons to an LLM for contract enrichment (not implemented in this version)."""

    def enrich(self, draft: FunctionDraft, prompt: str) -> str:  # pragma: no cover - interface stub
        raise NotImplementedError("ContractEnricher is an extension point; provide an LLM-backed implementation")
