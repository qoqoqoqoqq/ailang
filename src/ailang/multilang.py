"""多语言语义骨架 adapter（TypeScript / Rust / Go）。

与 Python 的 ``adapter.py`` 同构：只读宿主源码，用 tree-sitter 解析，
抽取函数/方法签名、调用依赖、effect 线索与文档注释，输出同一个
``FunctionDraft`` / ``ProjectDraft``，进而复用 ``query`` / ``semantic_ir``。

边界：这里只输出源码可客观推导的骨架（draft），不臆测行为结论；
契约/前置后置等语义由上层 LLM enriched（留接口，不在此实现）。

tree-sitter 是可选依赖：模块导入不强制依赖，缺失时给出明确错误提示。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Iterable

from .adapter import FunctionDraft, ProjectDraft
from .crosslang import HostLanguage


# 各语言的调用/effect 启发式，与 Python adapter 保持同一词表口径。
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
    """按文件扩展名推断宿主语言；未知返回 None。"""
    return _SUFFIXES.get(suffix.lower())


def _ts_language(host: HostLanguage) -> Any:
    """加载 tree-sitter Language 对象；缺依赖时抛清晰错误。"""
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
    except ImportError as exc:  # pragma: no cover - 依赖缺失路径在测试环境不触发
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
    """从 call_expression 还原可读调用名（含命名空间链）。"""
    func = _field(node, "function")
    if func is None:
        return ""
    # function 字段通常是 identifier / scoped_identifier / selector_expression / member_expression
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
    # 参数节点：TS required_parameter/optional_parameter，Rust parameter，Go parameter_declaration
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
    """C 的参数在 function_declarator.parameters 里，declarator 可能嵌套 pointer_declarator。"""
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
        # pointer_declarator / array_declarator 内层还是 identifier
        while decl is not None and decl.type in ("pointer_declarator", "array_declarator"):
            decl = _field(decl, "declarator")
        if decl is not None:
            out.append(_text(decl).strip())
        elif sub.named_children:
            # 形如 void 或具名 struct 参数，退化取最后一个 identifier
            ids = [n for n in _walk(sub) if n.type == "identifier"]
            if ids:
                out.append(_text(ids[-1]).strip())
    if out and out[0] == "void":  # f(void) 表示无参数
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
    """取函数声明上方的行注释作为 docstring（保守：紧邻上一行）。"""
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
    """找出函数声明节点；TS 额外支持箭头函数赋值。"""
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
    """解析单个源文件文本，返回语义草案列表。"""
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
    """解析一个目录下指定语言的全部源文件，合并为 ProjectDraft。"""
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


# LLM 补契约的扩展点：只定义协议，不实现，留给后续接入。
class ContractEnricher:
    """把语义骨架交给 LLM 补契约的接口（本版不实现）。"""

    def enrich(self, draft: FunctionDraft, prompt: str) -> str:  # pragma: no cover - 接口
        raise NotImplementedError("ContractEnricher is an extension point; provide an LLM-backed implementation")
