"""宿主语言 adapter：把真实 Python 代码库解析成 ailang 语义层草案。

这是"可挂到现有代码库、渐进采用"核心差异的落地：
- 只读宿主源码，绝不修改它；
- 用 Python 标准库 ``ast`` 提取函数/类签名、调用依赖、effect 线索；
- 生成的是**草案（draft）**——客观事实，不含任务答案；由 AI 后续润色/补契约。

设计约束（见 docs/.../2026-12-19-ai-language-design.md「给后续 AI 的提醒」）：
- 语义层是外挂产物，不写回宿主源码；
- 语义事实必须可从源码客观推导，不能臆测行为结论。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import ast
from typing import Any

from .crosslang import HostLanguage, IRFunction, SemanticIR
from .query import FunctionRecord, ProjectIndex


# 根据调用名/属性名推断 effect 的启发式规则（保守：只标明显的）。
_EFFECT_HINTS: dict[str, tuple[str, ...]] = {
    "network": (
        "requests", "httpx", "urllib", "aiohttp", "fetch", "openai",
        "invoke", "create", "chat", "completion", "urlopen", "post", "get",
    ),
    "database": ("execute", "query", "commit", "session", "sqlalchemy", "cursor"),
    "read_file": ("open", "read_text", "read_bytes", "load", "json.load"),
    "write_file": ("write", "write_text", "dump", "save", "mkdir", "unlink"),
    "cache": ("cache", "redis", "memo", "setex", "hset"),
    "raise": ("raise",),
    "parse": ("json.loads", "parse", "loads", "validate", "coerce"),
}


@dataclass(frozen=True)
class FunctionDraft:
    """从源码提取的一个函数语义草案。"""

    name: str
    params: tuple[str, ...]
    dependencies: tuple[str, ...]
    effects: tuple[str, ...]
    docstring: str
    origin: str
    line: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "params": list(self.params),
            "dependencies": list(self.dependencies),
            "effects": list(self.effects),
            "docstring": self.docstring,
            "origin": self.origin,
            "line": self.line,
        }


@dataclass(frozen=True)
class ProjectDraft:
    """一个 Python 项目的语义层草案。"""

    root: str
    functions: tuple[FunctionDraft, ...]
    files_scanned: int
    parse_errors: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "files_scanned": self.files_scanned,
            "parse_errors": list(self.parse_errors),
            "functions": [f.to_dict() for f in self.functions],
        }

    def project_index(self) -> ProjectIndex:
        """转换成可查询的 ProjectIndex。"""
        index = ProjectIndex()
        for f in self.functions:
            index.add(FunctionRecord(f.name, list(f.dependencies), list(f.effects)))
        return index

    def semantic_ir(self) -> SemanticIR:
        """转换成宿主无关的 SemanticIR。"""
        ir = SemanticIR()
        for f in self.functions:
            ir.add(IRFunction(f.name, list(f.params), list(f.effects), f.origin))
        return ir


def _call_name(node: ast.Call) -> str:
    """把调用表达式还原成可读名字：f(...) / obj.method(...) / mod.f(...)。"""
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        parts: list[str] = [func.attr]
        cur: ast.expr = func.value
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name):
            parts.append(cur.id)
        return ".".join(reversed(parts))
    return ""


def _infer_effects(node: ast.AST) -> tuple[str, ...]:
    """从函数体里的调用/异常推断 effect 线索（保守启发式）。"""
    found: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            name = _call_name(sub).lower()
            for effect, hints in _EFFECT_HINTS.items():
                if any(h in name for h in hints):
                    found.add(effect)
        elif isinstance(sub, ast.Raise):
            found.add("raise")
    # 排序保证可复现。
    return tuple(sorted(found))


def _extract_functions(tree: ast.Module, origin: str) -> list[FunctionDraft]:
    """从单个模块的 AST 提取顶层函数与方法。"""
    drafts: list[FunctionDraft] = []
    # 收集所有 FunctionDef（含类方法），限定非空 dependencies 由调用边提取。
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        params = tuple(
            a.arg
            for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)
            if a.arg not in ("self", "cls")
        )
        deps: set[str] = set()
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                name = _call_name(sub)
                if name:
                    deps.add(name if "." in name else name)
        effects = _infer_effects(node)
        drafts.append(
            FunctionDraft(
                name=node.name,
                params=params,
                dependencies=tuple(sorted(deps)),
                effects=effects,
                docstring=(ast.get_docstring(node) or "").strip(),
                origin=origin,
                line=node.lineno,
            )
        )
    return drafts


def parse_project(root: str | Path, *, max_files: int = 500) -> ProjectDraft:
    """解析一个 Python 项目目录，生成语义层草案。

    只读取 ``.py`` 文件，跳过隐藏目录与常见虚拟环境目录；遇到语法错误
    记录到 ``parse_errors`` 并继续，不中断整体解析。
    """
    root_path = Path(root).resolve()
    if not root_path.is_dir():
        raise ValueError(f"not a directory: {root_path}")

    skip_dirs = {".venv", "venv", "__pycache__", ".git", "node_modules", ".tox", "site-packages"}
    functions: list[FunctionDraft] = []
    parse_errors: list[str] = []
    files = sorted(root_path.rglob("*.py"))
    scanned = 0

    for path in files:
        if any(part in skip_dirs or part.startswith(".") for part in path.parts):
            continue
        if scanned >= max_files:
            break
        try:
            source = path.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(source, filename=str(path))
        except (SyntaxError, OSError) as exc:
            parse_errors.append(f"{path.relative_to(root_path)}: {exc}")
            continue
        scanned += 1
        rel = str(path.relative_to(root_path)).replace("\\", "/")
        functions.extend(_extract_functions(tree, rel))

    return ProjectDraft(
        root=str(root_path),
        functions=tuple(functions),
        files_scanned=scanned,
        parse_errors=tuple(parse_errors),
    )
