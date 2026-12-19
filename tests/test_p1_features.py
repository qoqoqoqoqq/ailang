"""P1 功能：不确定性量化 / 一致性守护 / 结构化查询。TDD 测试。"""

from ailang.consistency import ConsistencyGuard, SemanticSnapshot, SourceFingerprint
from ailang.diagnostics import DiagnosticCode, DiagnosticSeverity
from ailang.trust import Obligation, ObligationState
from ailang.uncertainty import Confidence, UncertaintyMarker, ReviewQueue
from ailang.query import (
    FunctionRecord,
    ProjectIndex,
    Query,
    QueryField,
    QueryOperator,
)


# ---------- P1-1 不确定性量化 ----------

def test_unverified_marker_carries_reason_and_confidence():
    marker = UncertaintyMarker(
        function="fetch",
        obligation=Obligation("error-handling", ObligationState.RUNTIME_CHECK),
        reason="uncertain about error handling",
        confidence=Confidence.LOW,
    )

    assert marker.is_low_confidence is True
    assert marker.reason == "uncertain about error handling"


def test_review_queue_only_highlights_low_confidence():
    queue = ReviewQueue()
    queue.add(
        UncertaintyMarker("a", Obligation("post", ObligationState.RUNTIME_CHECK), "why a", Confidence.LOW)
    )
    queue.add(
        UncertaintyMarker("b", Obligation("post", ObligationState.RUNTIME_CHECK), "why b", Confidence.HIGH)
    )
    queue.add(
        UncertaintyMarker("c", Obligation("post", ObligationState.RUNTIME_CHECK), "why c", Confidence.MEDIUM)
    )

    highlights = queue.highlights()

    assert len(highlights) == 1
    assert highlights[0].function == "a"


# ---------- P1-2 一致性守护 ----------

def test_consistency_guard_detects_drift():
    """源码指纹变了但语义快照没更新 → 报漂移。"""
    guard = ConsistencyGuard()
    snapshot = SemanticSnapshot(
        function="add",
        semantic_hash="old-hash",
        source=SourceFingerprint(path="math.py", content_hash="new-hash"),
    )

    report = guard.check([snapshot])

    assert report.has_drift is True
    assert report.drifts[0].code == DiagnosticCode.CONSISTENCY_DRIFT
    assert "add" in report.drifts[0].message


def test_consistency_guard_clean_when_in_sync():
    guard = ConsistencyGuard()
    snapshot = SemanticSnapshot(
        function="add",
        semantic_hash="hash-v1",
        source=SourceFingerprint(path="math.py", content_hash="hash-v1"),
    )

    report = guard.check([snapshot])

    assert report.has_drift is False
    assert not report.drifts


# ---------- P1-3 结构化查询 ----------

def build_index() -> ProjectIndex:
    index = ProjectIndex()
    index.add(FunctionRecord("fetch", dependencies=["parse"], effects=["NETWORK"]))
    index.add(FunctionRecord("parse", dependencies=[], effects=[]))
    index.add(FunctionRecord("save", dependencies=["parse"], effects=["DATABASE"]))
    return index


def test_query_functions_by_dependency():
    index = build_index()
    query = Query(field=QueryField.DEPENDENCIES, op=QueryOperator.CONTAINS, value="parse")

    results = index.query(query)

    assert {r.function_name for r in results} == {"fetch", "save"}


def test_query_functions_by_effect():
    index = build_index()
    query = Query(field=QueryField.EFFECTS, op=QueryOperator.CONTAINS, value="NETWORK")

    results = index.query(query)

    assert [r.function_name for r in results] == ["fetch"]


def test_query_is_reproducible():
    """同样查询两次结果一致（可复现探索）。"""
    index = build_index()
    query = Query(field=QueryField.DEPENDENCIES, op=QueryOperator.CONTAINS, value="parse")

    first = index.query(query)
    second = index.query(query)

    assert [r.function_name for r in first] == [r.function_name for r in second]
