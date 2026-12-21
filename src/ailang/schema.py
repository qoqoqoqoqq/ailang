"""Stable output schema for the semantic layer (P0: inspired by Repomix's XML
+ three inclusion levels).

Goal: give AI/tools a **deterministic, diffable, lossless** semantic context.

- Root partition ``<ailang_context>`` with a fixed sub-partition order:
  ``<file_summary>`` → ``<skeleton>`` → ``<effects>`` → ``<contracts>`` → ``<obligations>``.
- Three inclusion levels: ``minimal`` (summary + skeleton only), ``standard``
  (+ effects + contracts), ``full`` (+ obligations).
- **Function source bodies are not inlined by default**: the skeleton only
  carries objective fields such as name/params/dependencies/effect
  tags/obligation states; full semantics are expanded on demand with
  :func:`hydrate_function`.
- **The semantic layer is never handed to lossy compression**: all fields are
  emitted as-is, no truncation, no summarization, no drops.

Uses only the stdlib (``xml.etree.ElementTree`` + ``html.escape``) and
existing ailang types.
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
    """The three inclusion levels of the semantic context."""

    MINIMAL = "minimal"
    STANDARD = "standard"
    FULL = "full"


@dataclass(frozen=True)
class _Fn:
    """Internal function view unifying the three input kinds (objective fields only, no source body)."""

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
    """Return (functions sorted by name, root, files_scanned, parse_errors)."""
    if isinstance(source, ProjectDraft):
        fns = tuple(_coerce_fn(f) for f in source.functions)
        root, scanned, errors = source.root, source.files_scanned, source.parse_errors
    elif isinstance(source, FunctionDraft):
        fns = (_coerce_fn(source),)
        root, scanned, errors = "", 0, ()
    elif isinstance(source, SemanticIR):
        # SemanticIR only exposes get/add/emit; sort its registered functions
        # by name for determinism.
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
    # Singular <effect> / <obligation_state>: the skeleton always carries the
    # objective tags, but never the <effects>/<obligations> partition names
    # (those two levels are controlled by inclusion).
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
    max_functions: int | None = None,
) -> str:
    """Render ProjectDraft / FunctionDraft / SemanticIR into a stable XML context.

    ``contracts``: ``{function name: (contract text, ...)}``; ``obligations``:
    ``{function name: (Obligation, ...)}``. Both default to empty; semantic
    fields are emitted as-is, uncompressed.
    ``max_functions``: when given (≥1), keep only the top-N functions ranked by
    semantic fields (same ranking as ``/api/budget``) across every section.
    """
    level = _level(inclusion)
    contracts = contracts or {}
    obligations = obligations or {}
    fns, root, scanned, errors = _normalize(source)

    if max_functions is not None:
        if max_functions < 1:
            raise ValueError("max_functions must be >= 1")
        from .budget import rank_functions

        # rank_functions accepts IRFunction; _Fn is schema-internal and carries
        # the same name/params/effects needed for semantic ranking.
        rankable = [IRFunction(f.name, list(f.params), list(f.effects)) for f in fns]
        keep = {
            item.name
            for item in rank_functions(rankable, obligations=obligations)[:max_functions]
        }
        fns = tuple(fn for fn in fns if fn.name in keep)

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
    """Fully expand semantics by function name (skeleton + effects + contracts + obligations)."""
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
    """Deterministic indented serialization; escapes with the stdlib to avoid lxml/minidom whitespace differences."""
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
