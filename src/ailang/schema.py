"""语义层稳定输出 schema（P0：借鉴 Repomix 的 XML + 三级 inclusion）。

目标：给 AI/工具一份**确定性、可 diff、无损**的语义上下文。

- 根分区 ``<ailang_context>``，固定子分区顺序：
  ``<file_summary>`` → ``<skeleton>`` → ``<effects>`` → ``<contracts>`` → ``<obligations>``。
- 三级 inclusion：``minimal``（仅 summary + skeleton）、``standard``（+ effects
  + contracts）、``full``（+ obligations）。
- **实现体（函数源码 body）默认不内联**：skeleton 只给 name/params/dependencies/
  effect 标签/义务状态等客观字段；完整语义按需用 :func:`hydrate_function` 展开。
- **语义层绝不交给有损压缩**：所有字段原样输出，不截断、不摘要、不丢弃。

只用 stdlib（``xml.etree.ElementTree`` + ``html.escape``）与现有 ailang 类型。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from html import escape as _escape
from typing import Any, Iterable, Mapping
from xml.etree import ElementTree as ET

from .adapter import FunctionDraft, ProjectDraft
from .crosslang import IRFunction, SemanticIR
from .trust import Obligation


class InclusionLevel(str, Enum):
    """语义上下文的三级 inclusion。"""

    MINIMAL = "minimal"
    STANDARD = "standard"
    FULL = "full"


@dataclass(frozen=True)
class _Fn:
    """三种输入统一的内部函数视图（全部客观字段，无源码 body）。"""

    name: str
    params: tuple[str, ...] = ()
    dependencies: tuple[str, ...] = ()
    effects: tuple[str, ...] = ()
    docstring: str = ""
    origin: str = ""
    line: int = 0


def _coerce_fn(fn: Any) -> _Fn:
    if isinstance(fn, FunctionDraft):
        return _Fn(
            name=fn.name,
            params=tuple(fn.params),
            dependencies=tuple(fn.dependencies),
            effects=tuple(fn.effects),
            docstring=fn.docstring,
            origin=fn.origin,
            line=fn.line,
        )
    if isinstance(fn, IRFunction):
        return _Fn(
            name=fn.name,
            params=tuple(fn.params),
            dependencies=tuple(getattr(fn, "dependencies", ()) or ()),
            effects=tuple(fn.effects),
            docstring=getattr(fn, "docstring", "") or "",
            origin=fn.origin,
            line=int(getattr(fn, "line", 0) or 0),
        )
    if isinstance(fn, _Fn):
        return fn
    raise TypeError(f"unsupported function type: {type(fn).__name__}")


def _normalize(source: Any) -> tuple[tuple[_Fn, ...], str, int, tuple[str, ...]]:
    """返回 (按名字排序的函数, root, files_scanned, parse_errors)。"""
    if isinstance(source, ProjectDraft):
        fns = tuple(_coerce_fn(f) for f in source.functions)
        root, scanned, errors = source.root, source.files_scanned, source.parse_errors
    elif isinstance(source, FunctionDraft):
        fns = (_coerce_fn(source),)
        root, scanned, errors = "", 0, ()
    elif isinstance(source, SemanticIR):
        # SemanticIR 只暴露 get/add/emit；为确定性按名字排序其已注册函数。
        registered = getattr(source, "_functions", {}) or {}
        fns = tuple(_coerce_fn(f) for f in registered.values())
        root, scanned, errors = "", 0, ()
    elif isinstance(source, (list, tuple)):
        fns = tuple(_coerce_fn(f) for f in source)
        root, scanned, errors = "", 0, ()
    else:
        raise TypeError(f"unsupported source type: {type(source).__name__}")
    return (
        tuple(sorted(fns, key=lambda f: f.name)),
        root,
        scanned,
        tuple(errors or ()),
    )


def _level(inclusion: InclusionLevel | str) -> InclusionLevel:
    try:
        return InclusionLevel(inclusion)
    except ValueError as exc:
        raise ValueError(f"invalid inclusion level: {inclusion!r}") from exc


def _add(parent: ET.Element, tag: str, **attrs: str) -> ET.Element:
    el = ET.SubElement(parent, tag)
    for key, value in attrs.items():
        el.set(key, str(value))
    return el


def _append_value_list(parent: ET.Element, tag: str, item_tag: str, values: Iterable[str]) -> None:
    for value in sorted(values):
        _add(parent, item_tag, value=value)


def _render_skeleton(
    parent: ET.Element,
    fn: _Fn,
    obligations: Mapping[str, Any],
) -> None:
    f = _add(parent, "function", name=fn.name, origin=fn.origin, line=fn.line)
    if fn.docstring:
        ET.SubElement(f, "docstring").text = fn.docstring
    params = _add(f, "params")
    for p in fn.params:
        _add(params, "param", name=p)
    deps = _add(f, "dependencies")
    for d in fn.dependencies:
        _add(deps, "dependency", name=d)
    # 单数 <effect> / <obligation_state>：skeleton 恒给出客观标签，
    # 但绝不使用 <effects>/<obligations> 分区名（那两级由 inclusion 控制）。
    for e in fn.effects:
        _add(f, "effect", value=e)
    for ob in obligations.get(fn.name, ()):
        _add(
            f,
            "obligation_state",
            name=ob.name,
            state=ob.state.value if hasattr(ob.state, "value") else str(ob.state),
        )


def _render_effects_section(parent: ET.Element, fns: tuple[_Fn, ...]) -> None:
    for fn in fns:
        if not fn.effects:
            continue
        f = _add(parent, "function", name=fn.name)
        for e in fn.effects:
            _add(f, "effect", value=e)


def _render_contracts_section(
    parent: ET.Element,
    fns: tuple[_Fn, ...],
    contracts: Mapping[str, Any],
) -> None:
    known = {f.name for f in fns}
    for name in sorted(contracts):
        if name not in known or not contracts[name]:
            continue
        f = _add(parent, "function", name=name)
        for clause in contracts[name]:
            ET.SubElement(f, "clause").text = str(clause)


def _render_obligations_section(
    parent: ET.Element,
    fns: tuple[_Fn, ...],
    obligations: Mapping[str, Any],
) -> None:
    known = {f.name for f in fns}
    for name in sorted(obligations):
        if name not in known or not obligations[name]:
            continue
        f = _add(parent, "function", name=name)
        for ob in obligations[name]:
            _add(
                f,
                "obligation",
                name=ob.name,
                state=ob.state.value if hasattr(ob.state, "value") else str(ob.state),
            )


def render_context(
    source: Any,
    *,
    inclusion: InclusionLevel | str = InclusionLevel.STANDARD,
    contracts: Mapping[str, Any] | None = None,
    obligations: Mapping[str, Any] | None = None,
) -> str:
    """把 ProjectDraft / FunctionDraft / SemanticIR 渲染为稳定 XML 上下文。

    ``contracts``: ``{函数名: (契约文本, ...)}``；``obligations``:
    ``{函数名: (Obligation, ...)}``。二者默认空；语义字段原样输出，不压缩。
    """
    level = _level(inclusion)
    contracts = contracts or {}
    obligations = obligations or {}
    fns, root, scanned, errors = _normalize(source)

    ctx = ET.Element("ailang_context", {"schema_version": "1"})

    summary = _add(
        ctx,
        "file_summary",
        root=root,
        files_scanned=scanned,
        function_count=len(fns),
    )
    parse_errors = _add(summary, "parse_errors", count=len(errors))
    for err in errors:
        ET.SubElement(parse_errors, "error").text = str(err)

    skeleton = _add(ctx, "skeleton")
    for fn in fns:
        _render_skeleton(skeleton, fn, obligations)

    if level in (InclusionLevel.STANDARD, InclusionLevel.FULL):
        _render_effects_section(_add(ctx, "effects"), fns)
        _render_contracts_section(_add(ctx, "contracts"), fns, contracts)

    if level == InclusionLevel.FULL:
        _render_obligations_section(_add(ctx, "obligations"), fns, obligations)

    return _pretty(ctx) + "\n"


def hydrate_function(
    source: Any,
    name: str,
    *,
    contracts: Mapping[str, Any] | None = None,
    obligations: Mapping[str, Any] | None = None,
) -> str:
    """按函数名展开完整语义（skeleton + effects + contracts + obligations）。"""
    contracts = contracts or {}
    obligations = obligations or {}
    fns, _root, _scanned, _errors = _normalize(source)
    match = next((f for f in fns if f.name == name), None)
    if match is None:
        raise KeyError(f"unknown function: {name}")

    root = ET.Element("hydrated_function", {"name": name})
    skeleton = _add(root, "skeleton")
    _render_skeleton(skeleton, match, obligations)
    _render_effects_section(_add(root, "effects"), (match,))
    _render_contracts_section(_add(root, "contracts"), (match,), {name: contracts[name]} if name in contracts else {})
    _render_obligations_section(_add(root, "obligations"), (match,), obligations)
    return _pretty(root) + "\n"


def _pretty(elem: ET.Element, level: int = 0) -> str:
    """确定性的缩进序列化；用 stdlib 转义，避免依赖 lxml/minidom 的空白差异。"""
    ind = "  " * level
    attrs = "".join(f' {k}="{_escape(v, quote=True)}"' for k, v in elem.attrib.items())
    text = _escape(elem.text, quote=False) if elem.text else ""
    children = list(elem)
    if not children:
        return f"{ind}<{elem.tag}{attrs}>{text}</{elem.tag}>" if text else f"{ind}<{elem.tag}{attrs} />"
    lines = [f"{ind}<{elem.tag}{attrs}>"]
    if text:
        lines.append(f"{ind}  {text}")
    lines.extend(_pretty(child, level + 1) for child in children)
    lines.append(f"{ind}</{elem.tag}>")
    return "\n".join(lines)
