"""Host language adapter: parse a real Python codebase into an ailang semantic layer draft.

This is the implementation of the core differentiator of "mounting onto existing
codebases with incremental adoption":
- Reads host source code only, never modifies it;
- Uses the Python standard library ``ast`` to extract function/class signatures,
  call dependencies, and effect clues;
- Produces a **draft** — objective facts, no task answers; the AI refines it and
  fills in contracts afterwards.

Design constraints (see docs/.../2026-12-19-ai-language-design.md, the "reminder
for future AI" section):
- The semantic layer is an external artifact, never written back into host source;
- Semantic facts must be objectively derivable from source code, never guessing
  behavioral conclusions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import ast
from typing import Any

from .crosslang import HostLanguage, IRFunction, SemanticIR
from .query import FunctionRecord, ProjectIndex


# Heuristic rules for inferring effects from call/attribute names (conservative:
# only flag the obvious ones).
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
    """A per-function semantic draft extracted from source code."""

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
    """A semantic layer draft for a Python project."""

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
        """Convert into a queryable ProjectIndex."""
        index = ProjectIndex()
        for f in self.functions:
            index.add(FunctionRecord(f.name, list(f.dependencies), list(f.effects)))
        return index

    def semantic_ir(self) -> SemanticIR:
        """Convert into a host-agnostic SemanticIR."""
        ir = SemanticIR()
        for f in self.functions:
            ir.add(IRFunction(f.name, list(f.params), list(f.effects), f.origin))
        return ir


def _call_name(node: ast.Call) -> str:
    """Reconstruct a readable name from a call expression: f(...) / obj.method(...) / mod.f(...)."""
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
    """Infer effect clues from calls/exceptions in a function body (conservative heuristic)."""
    found: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            name = _call_name(sub).lower()
            for effect, hints in _EFFECT_HINTS.items():
                if any(h in name for h in hints):
                    found.add(effect)
        elif isinstance(sub, ast.Raise):
            found.add("raise")
    # Sorting guarantees reproducibility.
    return tuple(sorted(found))


def _extract_functions(tree: ast.Module, origin: str) -> list[FunctionDraft]:
    """Extract top-level functions and methods from a single module's AST."""
    drafts: list[FunctionDraft] = []
    # Collect all FunctionDef nodes (including class methods); non-empty
    # dependencies are extracted from call edges.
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
    """Parse a Python project directory and produce a semantic layer draft.

    Reads only ``.py`` files, skipping hidden directories and common virtualenv
    directories; syntax errors are recorded in ``parse_errors`` and parsing
    continues without aborting the whole run.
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
