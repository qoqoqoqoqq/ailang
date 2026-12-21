"""tests/test_schema.py — 语义层稳定输出 schema（P0：Repomix XML + 三级 inclusion）。

TDD：先写失败测试，确认因缺少 ailang.schema 而红，再写最少实现转绿。
"""

from __future__ import annotations

import pytest

from ailang.adapter import FunctionDraft, ProjectDraft
from ailang.crosslang import IRFunction, SemanticIR
from ailang.schema import InclusionLevel, hydrate_function, render_context
from ailang.trust import Obligation, ObligationState


def _fn(
    name: str = "foo",
    *,
    params=("u",),
    dependencies=("bar",),
    effects=("network",),
    docstring: str = "",
    origin: str = "mod.py",
    line: int = 7,
) -> FunctionDraft:
    return FunctionDraft(
        name=name,
        params=tuple(params),
        dependencies=tuple(dependencies),
        effects=tuple(effects),
        docstring=docstring,
        origin=origin,
        line=line,
    )


def _project(*functions: FunctionDraft) -> ProjectDraft:
    return ProjectDraft(
        root="/proj",
        functions=tuple(functions),
        files_scanned=3,
        parse_errors=(),
    )


def test_full_contains_all_section_tags():
    xml = render_context(_project(_fn()), inclusion=InclusionLevel.FULL)
    for tag in (
        "ailang_context",
        "file_summary",
        "skeleton",
        "effects",
        "contracts",
        "obligations",
    ):
        assert f"<{tag}" in xml, tag


def test_minimal_only_file_summary_and_skeleton():
    xml = render_context(_project(_fn()), inclusion=InclusionLevel.MINIMAL)
    assert "<file_summary" in xml
    assert "<skeleton" in xml
    assert "<effects" not in xml
    assert "<contracts" not in xml
    assert "<obligations" not in xml


def test_standard_has_effects_and_contracts_but_not_obligations():
    xml = render_context(_project(_fn()), inclusion="standard")
    assert "<effects" in xml
    assert "<contracts" in xml
    assert "<obligations" not in xml


def test_default_inclusion_is_standard():
    xml = render_context(_project(_fn()))
    assert "<effects" in xml
    assert "<contracts" in xml
    assert "<obligations" not in xml


def test_deterministic_same_input_twice():
    project = _project(_fn("a"), _fn("b"))
    assert render_context(project, inclusion=InclusionLevel.FULL) == render_context(
        project, inclusion=InclusionLevel.FULL
    )


def test_function_order_does_not_affect_output():
    a, b = _fn("a"), _fn("b")
    assert render_context(_project(a, b)) == render_context(_project(b, a))


def test_xml_escaping():
    fn = _fn(name="weird<&>", docstring="a < b && c > d")
    xml = render_context(_project(fn), inclusion=InclusionLevel.FULL)
    assert "weird&lt;&amp;&gt;" in xml
    assert "&lt;" in xml
    assert "&amp;" in xml
    assert "a < b" not in xml


def test_obligation_states_rendered_in_full():
    fn = _fn("foo")
    obligations = {
        "foo": (
            Obligation("a", ObligationState.PROVED),
            Obligation("b", ObligationState.RUNTIME_CHECK),
            Obligation("c", ObligationState.ASSUMED),
        )
    }
    xml = render_context(
        _project(fn), inclusion=InclusionLevel.FULL, obligations=obligations
    )
    assert 'state="proved"' in xml
    assert 'state="runtime_check"' in xml
    assert 'state="assumed"' in xml


def test_hydrate_returns_full_function_semantics():
    obligations = {"foo": (Obligation("purity", ObligationState.PROVED),)}
    contracts = {"foo": ("result >= 0",)}
    hydrated = hydrate_function(
        _project(_fn("foo"), _fn("other")),
        "foo",
        contracts=contracts,
        obligations=obligations,
    )
    assert "foo" in hydrated
    assert "result &gt;= 0" in hydrated
    assert "purity" in hydrated
    assert "proved" in hydrated
    assert "other" not in hydrated


def test_hydrate_unknown_function_raises():
    with pytest.raises(KeyError):
        hydrate_function(_project(_fn("foo")), "missing")


def test_render_context_max_functions_selects_top_by_semantic_rank():
    """max_functions caps the skeleton by semantic rank (not source order)."""
    low = _fn("low_effect", effects=("parse",), origin="a.py")
    high = _fn("high_effect", effects=("network", "database"), origin="b.py")
    mid = _fn("mid_effect", effects=("cache",), origin="c.py")
    other = _fn("other", effects=("read_file",), origin="d.py")
    project = _project(low, high, mid, other)

    xml = render_context(project, inclusion=InclusionLevel.MINIMAL, max_functions=2)

    assert 'name="high_effect"' in xml
    assert 'name="other"' in xml          # read_file(15) > cache(10) > parse(5)
    assert 'name="mid_effect"' not in xml
    assert 'name="low_effect"' not in xml
    assert xml.count("<function ") == 2


def test_render_context_max_functions_caps_all_sections():
    """max_functions also limits the effects/contracts/obligations sections."""
    a = _fn("a", effects=("network",))
    b = _fn("b", effects=("database",))
    c = _fn("c", effects=("parse",))
    obligations = {"a": (Obligation("p", ObligationState.PROVED),)}
    contracts = {"a": ("x >= 0",)}
    xml = render_context(
        _project(c, b, a),
        inclusion=InclusionLevel.FULL,
        max_functions=2,
        contracts=contracts,
        obligations=obligations,
    )
    assert 'name="a"' in xml and 'name="b"' in xml
    assert 'name="c"' not in xml
    # Each section independently excludes c; contracts/obligations only for a.
    for tag in ("skeleton", "effects", "contracts", "obligations"):
        section = xml.split(f"<{tag}>", 1)[1].split(f"</{tag}>", 1)[0] if f"<{tag}>" in xml else ""
        assert 'name="c"' not in section


def test_no_implementation_body_inlined():
    xml = render_context(_project(_fn("compute")), inclusion=InclusionLevel.FULL)
    assert "return" not in xml
    assert "for " not in xml
    assert "yield" not in xml


def test_empty_project_renders():
    xml = render_context(_project(), inclusion=InclusionLevel.FULL)
    assert "<ailang_context" in xml
    assert "<skeleton" in xml
    assert "<file_summary" in xml


def test_render_accepts_semantic_ir():
    ir = SemanticIR()
    ir.add(IRFunction("foo", ["u"], ["network"], "mod.py"))
    xml = render_context(ir, inclusion=InclusionLevel.FULL)
    assert "foo" in xml
    assert "<skeleton" in xml


def test_render_accepts_single_function_draft():
    xml = render_context(_fn("solo"), inclusion=InclusionLevel.FULL)
    assert "solo" in xml
    assert "<skeleton" in xml


def test_invalid_inclusion_raises():
    with pytest.raises(ValueError):
        render_context(_project(_fn()), inclusion="bogus")


def test_no_lossy_compression_of_semantic_fields():
    long_doc = "x" * 200
    fn = _fn("foo", docstring=long_doc)
    xml = render_context(_project(fn), inclusion=InclusionLevel.FULL)
    assert long_doc in xml  # 语义字段不截断
