"""tests/test_symbols.py — 跨语言稳定 symbol ID 与变化分类（TDD）。

先写失败测试亲眼见红，再实现 src/ailang/symbols.py 转绿。
"""

from __future__ import annotations

import pytest

from ailang.adapter import FunctionDraft
from ailang.crosslang import IRFunction
from ailang.query import FunctionRecord
from ailang.symbols import (
    SIMILARITY_THRESHOLD,
    ChangeSet,
    classify_changes,
    from_draft,
    symbol_id,
)


def _fp(*tokens: str) -> frozenset[str]:
    return frozenset(tokens)


# --- ID 格式 / 确定性 / 跨语言区分 ---

def test_id_format_and_determinism():
    sid = symbol_id("fetch_user", language="python", path="app/api.py")
    assert sid == "ailang:python:app/api.py:fetch_user:function"
    assert symbol_id("fetch_user", language="python", path="app/api.py") == sid


def test_id_with_role_and_path_normalization():
    assert (
        symbol_id("run", language="rust", path="src\\main.rs", role="method")
        == "ailang:rust:src/main.rs:run:method"
    )
    assert (
        symbol_id("fetch", language="python", path="./app/api.py")
        == "ailang:python:app/api.py:fetch:function"
    )


def test_cross_language_distinct():
    py = symbol_id("fetch", language="python", path="api.py")
    ts = symbol_id("fetch", language="typescript", path="api.py")
    assert py != ts


def test_invalid_role_rejected():
    with pytest.raises(ValueError):
        symbol_id("x", language="python", path="a.py", role="variable")


# --- from_draft 接受三种类型 ---

def test_from_draft_uses_origin():
    draft = FunctionDraft(
        "fetch_user", ("uid",), ("db.query",), ("database",), "doc", "app/api.py", 42
    )
    assert from_draft(draft, language="python") == "ailang:python:app/api.py:fetch_user:function"


def test_from_ir_function_uses_origin():
    fn = IRFunction("add", ["a", "b"], ["parse"], "math.py")
    assert from_draft(fn, language="python") == "ailang:python:math.py:add:function"


def test_from_function_record_without_origin():
    rec = FunctionRecord("lookup", ["db"], ["database"])
    assert from_draft(rec, language="python") == "ailang:python::lookup:function"


# --- 五类变化 ---

def test_renamed_detected():
    old = "ailang:python:app/api.py:get_user:function"
    new = "ailang:python:app/api.py:fetch_user:function"
    before = {old: _fp("params:uid", "effects:database")}
    after = {new: _fp("params:uid", "effects:database", "effects:parse")}
    cs = classify_changes(before, after)
    assert cs.renamed == (f"{old}->{new}",)
    assert not cs.added and not cs.removed and not cs.moved and not cs.drifted


def test_moved_detected():
    old = "ailang:python:app/old.py:fetch_user:function"
    new = "ailang:python:app/new.py:fetch_user:function"
    cs = classify_changes([old], [new])
    assert cs.moved == (f"{old}->{new}",)
    assert not cs.added and not cs.removed


def test_drifted_detected():
    sid = "ailang:python:app/api.py:fetch_user:function"
    cs = classify_changes({sid: _fp("a", "b")}, {sid: _fp("a", "c")})
    assert cs.drifted == (sid,)
    assert not cs.added and not cs.removed and not cs.renamed and not cs.moved


def test_added_and_removed():
    a = "ailang:python:a.py:one:function"
    b = "ailang:python:b.py:two:function"
    cs = classify_changes([a], [b])
    assert cs.removed == (a,)
    assert cs.added == (b,)


# --- 边界 / 阈值 / 确定性 ---

def test_empty_collections():
    for before, after in (([], []), ({}, {})):
        cs = classify_changes(before, after)
        assert not cs.renamed and not cs.moved and not cs.drifted
        assert not cs.added and not cs.removed


def test_no_change():
    sid = "ailang:python:a.py:one:function"
    cs = classify_changes({sid: _fp("a")}, {sid: _fp("a")})
    assert not cs.renamed and not cs.moved and not cs.drifted
    assert not cs.added and not cs.removed


def test_fingerprint_threshold_boundary():
    old = "ailang:python:a.py:get:function"
    new = "ailang:python:a.py:fetch:function"
    # jaccard 正好 0.6（>= 阈值）→ renamed
    cs = classify_changes(
        {old: _fp("a", "b", "c", "d")},
        {new: _fp("a", "b", "c", "e")},
    )
    assert cs.renamed == (f"{old}->{new}",)
    # 低于阈值 → 不 renamed，退化为 added + removed
    cs2 = classify_changes(
        {old: _fp("a", "b", "c", "d")},
        {new: _fp("a", "b", "e", "f")},
    )
    assert not cs2.renamed
    assert cs2.added == (new,)
    assert cs2.removed == (old,)
    assert SIMILARITY_THRESHOLD == pytest.approx(0.6)


def test_list_input_has_no_fingerprint_evidence():
    old = "ailang:python:a.py:get:function"
    new = "ailang:python:a.py:fetch:function"
    cs = classify_changes([old], [new])
    assert not cs.renamed
    assert cs.added == (new,)
    assert cs.removed == (old,)


def test_deterministic_sorting():
    a1 = "ailang:python:a.py:z:function"
    a2 = "ailang:python:a.py:b:function"
    cs = classify_changes([], [a1, a2])
    assert cs.added == tuple(sorted([a1, a2]))
