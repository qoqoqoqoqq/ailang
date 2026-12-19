"""P1-1 与 P0-5 三态的衔接：不确定性只附加在需审核的义务上。TDD 测试。"""

from ailang.diagnostics import DiagnosticCode
from ailang.trust import Obligation, ObligationState
from ailang.uncertainty import Confidence, ReviewQueue, UncertaintyMarker


def test_marker_binds_to_an_obligation():
    obligation = Obligation("network-safe", ObligationState.ASSUMED)
    marker = UncertaintyMarker(
        function="fetch",
        obligation=obligation,
        reason="no proof of network safety",
        confidence=Confidence.LOW,
    )

    assert marker.obligation is obligation
    assert marker.obligation.state is ObligationState.ASSUMED


def test_marker_rejects_proved_obligation():
    """已证明的义务不该带不确定性标记。"""
    import pytest

    with pytest.raises(ValueError, match="proved"):
        UncertaintyMarker(
            function="add",
            obligation=Obligation("post", ObligationState.PROVED),
            reason="unnecessary",
            confidence=Confidence.LOW,
        )


def test_review_queue_highlights_assumed_obligations_even_if_confident():
    """仅假定义务无论置信度高低都必须高亮——它是三态里的审核重点。"""
    queue = ReviewQueue()
    queue.add(
        UncertaintyMarker(
            "fetch", Obligation("network-safe", ObligationState.ASSUMED),
            "unchecked", Confidence.HIGH,
        )
    )
    queue.add(
        UncertaintyMarker(
            "compute", Obligation("post", ObligationState.RUNTIME_CHECK),
            "runtime assertion", Confidence.HIGH,
        )
    )

    highlights = queue.highlights()

    assert len(highlights) == 1
    assert highlights[0].obligation.state is ObligationState.ASSUMED


def test_review_queue_highlights_low_confidence_runtime_checks():
    queue = ReviewQueue()
    queue.add(
        UncertaintyMarker(
            "compute", Obligation("post", ObligationState.RUNTIME_CHECK),
            "uncertain bound", Confidence.LOW,
        )
    )
    queue.add(
        UncertaintyMarker(
            "compute2", Obligation("post", ObligationState.RUNTIME_CHECK),
            "checked", Confidence.HIGH,
        )
    )

    highlights = queue.highlights()

    assert len(highlights) == 1
    assert highlights[0].function == "compute"


def test_unverified_diagnostic_code_removed():
    """旧两分法诊断码应被三态语义的码取代。"""
    assert not hasattr(DiagnosticCode, "UNVERIFIED")
