"""漂移可视化架构（ROADMAP P1-3）测试。

借鉴 Evidently 的 Report / Test Suite / 监控 UI 三层架构，只借结构不引库：
- DriftReport：一次检查的冻结汇总（from_consistency 对接真实守护报告）。
- DriftTestSuite：可复现的断言/阈值，evaluate 返回确定性的 TestResult。
- DriftTimeline + render_timeline_markdown：历史累积、时间排序、可 diff 视图。
- as_sarif_subset：对齐 SARIF 子集，供编辑器查看器复用。

这里用 RED-GREEN 验证；全部只用 stdlib，不碰其他模块。
"""
from __future__ import annotations

from ailang.consistency import (
    ConsistencyGuard,
    ConsistencyReport,
    SemanticSnapshot,
    SourceFingerprint,
)
from ailang.diagnostics import (
    Diagnostic,
    DiagnosticCode,
    DiagnosticSeverity,
    SourceLocation,
)
from ailang.drift_report import (
    DriftReport,
    DriftTestSuite,
    DriftTimeline,
    TestResult,
    as_sarif_subset,
    render_timeline_markdown,
)


def _guard_report(ledger: dict[str, str], *, snaps=None) -> ConsistencyReport:
    """用真实 ConsistencyGuard 逐文件账本生成报告。"""
    if snaps is None:
        snaps = [
            SemanticSnapshot("add", "h1", SourceFingerprint("math.py", "h1")),
            SemanticSnapshot("sub", "k1", SourceFingerprint("util.py", "k1")),
        ]
    return ConsistencyGuard().check(snaps, per_file_observed=ledger)


def _report(*, at_utc="", ledger=None, snaps=None) -> DriftReport:
    ledger = ledger if ledger is not None else {"math.py": "h2"}
    return DriftReport.from_consistency(
        _guard_report(ledger, snaps=snaps), at_utc=at_utc
    )


# ── 1. DriftReport：对接真实 ConsistencyGuard ──────────────────────────────

def test_from_consistency_counts_drifts_per_file():
    """逐文件账本只有 math.py 变 → 每文件计数精确指向 math.py。"""
    report = DriftReport.from_consistency(_guard_report({"math.py": "h2"}))
    assert report.drift_count == 1
    assert report.file_counts == (("math.py", 1),)


def test_from_consistency_counts_multiple_files_deterministically():
    report = DriftReport.from_consistency(
        _guard_report({"math.py": "h2", "util.py": "k2"})
    )
    assert report.drift_count == 2
    assert report.file_counts == (("math.py", 1), ("util.py", 1))


def test_from_consistency_extracts_affected_functions():
    report = DriftReport.from_consistency(
        _guard_report({"math.py": "h2", "util.py": "k2"})
    )
    assert report.affected_functions == ("add", "sub")


def test_from_consistency_extracts_stale_signals():
    report = DriftReport.from_consistency(_guard_report({"math.py": "h2"}))
    assert report.stale_signals == ("update_reported_success_but_drifted",)


def test_from_consistency_keeps_optional_at_utc():
    report = DriftReport.from_consistency(
        _guard_report({"math.py": "h2"}), at_utc="2026-12-20T10:00:00Z"
    )
    assert report.at_utc == "2026-12-20T10:00:00Z"


def test_from_consistency_groups_same_file_functions():
    snaps = [
        SemanticSnapshot("add", "h1", SourceFingerprint("math.py", "h1")),
        SemanticSnapshot("neg", "h1", SourceFingerprint("math.py", "h1")),
    ]
    report = DriftReport.from_consistency(_guard_report({"math.py": "h2"}, snaps=snaps))
    assert report.file_counts == (("math.py", 1),)
    assert report.affected_functions == ("add", "neg")


def test_to_dict_shape_is_serializable():
    data = _report(at_utc="2026-12-20T10:00:00Z").to_dict()
    assert set(data) == {
        "at_utc", "drift_count", "file_counts", "affected_functions",
        "stale_signals", "codes",
    }
    assert data["file_counts"] == {"math.py": 1}
    assert data["affected_functions"] == ["add"]
    assert data["codes"] == ["CONSISTENCY_DRIFT"]


# ── 2. DriftTestSuite：两种断言，确定性 ────────────────────────────────────

def test_fail_on_any_drift_fails_on_drift():
    result = DriftTestSuite(fail_on_any_drift=True).evaluate(_report())
    assert isinstance(result, TestResult)
    assert result.passed is False
    assert "CONSISTENCY_DRIFT" in result.reason


def test_fail_on_any_drift_passes_on_clean_report():
    clean = DriftReport.from_consistency(ConsistencyReport())
    result = DriftTestSuite(fail_on_any_drift=True).evaluate(clean)
    assert result.passed is True


def test_max_drifts_threshold_allows_within_limit():
    suite = DriftTestSuite(fail_on_any_drift=False, max_drifts=2)
    report = _report(ledger={"math.py": "h2", "util.py": "k2"})
    assert suite.evaluate(report).passed is True


def test_max_drifts_threshold_fails_over_limit():
    suite = DriftTestSuite(fail_on_any_drift=False, max_drifts=1)
    report = _report(ledger={"math.py": "h2", "util.py": "k2"})
    result = suite.evaluate(report)
    assert result.passed is False
    assert "max_drifts" in result.reason


def test_evaluate_is_deterministic():
    suite = DriftTestSuite(fail_on_any_drift=False, max_drifts=1)
    report = _report(ledger={"math.py": "h2", "util.py": "k2"})
    assert suite.evaluate(report) == suite.evaluate(report)


# ── 3. DriftTimeline：累积、排序、不可变 ───────────────────────────────────

def test_timeline_append_accumulates_and_entries_is_tuple():
    timeline = DriftTimeline()
    assert not timeline.entries
    timeline = timeline.append(_report(at_utc="2026-12-20T10:00:00Z"))
    timeline = timeline.append(_report(at_utc="2026-12-20T12:00:00Z"))
    assert isinstance(timeline.entries, tuple)
    assert len(timeline.entries) == 2


def test_timeline_sorted_by_at_utc():
    timeline = DriftTimeline()
    for ts in ("2026-12-20T12:00:00Z", "2026-12-20T09:00:00Z", "2026-12-20T11:00:00Z"):
        timeline = timeline.append(_report(at_utc=ts))
    assert [e.at_utc for e in timeline.entries] == [
        "2026-12-20T09:00:00Z",
        "2026-12-20T11:00:00Z",
        "2026-12-20T12:00:00Z",
    ]


def test_timeline_append_returns_new_instance():
    original = DriftTimeline()
    updated = original.append(_report(at_utc="2026-12-20T10:00:00Z"))
    assert not original.entries
    assert len(updated.entries) == 1


# ── 4. Markdown 渲染：可读表格、可 diff、空边界 ────────────────────────────

def test_markdown_contains_table_header():
    timeline = DriftTimeline().append(_report(at_utc="2026-12-20T10:00:00Z"))
    md = render_timeline_markdown(timeline)
    assert "| 时间 | 文件 | 受影响函数 | 信号 |" in md
    assert "| --- | --- | --- | --- |" in md


def test_markdown_rows_reflect_report_content():
    timeline = DriftTimeline().append(_report(at_utc="2026-12-20T10:00:00Z"))
    md = render_timeline_markdown(timeline)
    assert "2026-12-20T10:00:00Z" in md
    assert "math.py" in md
    assert "add" in md
    assert "update_reported_success_but_drifted" in md


def test_markdown_is_deterministic():
    timeline = DriftTimeline()
    for ts in ("2026-12-20T12:00:00Z", "2026-12-20T10:00:00Z"):
        timeline = timeline.append(_report(at_utc=ts))
    assert render_timeline_markdown(timeline) == render_timeline_markdown(timeline)


def test_markdown_empty_timeline():
    md = render_timeline_markdown(DriftTimeline())
    assert "暂无" in md
    assert "| 时间 |" not in md


# ── 5. SARIF 子集：ruleId / level / uri ────────────────────────────────────

def test_sarif_rule_id_and_uri():
    data = as_sarif_subset(_guard_report({"math.py": "h2"}))
    result = data["runs"][0]["results"][0]
    assert result["ruleId"] == "CONSISTENCY_DRIFT"
    assert result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == "math.py"


def test_sarif_severity_mapping():
    report = ConsistencyReport((
        Diagnostic(DiagnosticCode.CONSISTENCY_DRIFT, DiagnosticSeverity.ERROR,
                   "err", SourceLocation("f", 0),
                   metadata={"path": "a.py"}),
        Diagnostic(DiagnosticCode.VACUOUS_CONTRACT, DiagnosticSeverity.WARNING,
                   "warn", SourceLocation("g", 0),
                   metadata={"path": "b.py"}),
        Diagnostic(DiagnosticCode.QUERY_ERROR, DiagnosticSeverity.INFO,
                   "info", SourceLocation("h", 0),
                   metadata={"path": "c.py"}),
    ))
    levels = [r["level"] for r in as_sarif_subset(report)["runs"][0]["results"]]
    assert levels == ["error", "warning", "note"]


def test_sarif_has_version_and_transportable_shape():
    data = as_sarif_subset(_guard_report({"math.py": "h2"}))
    assert data["version"] == "2.1.0"
    assert set(data["runs"][0]) == {"results"}


def test_sarif_empty_report():
    assert as_sarif_subset(ConsistencyReport())["runs"][0]["results"] == []


# ── 6. 空输入边界 ──────────────────────────────────────────────────────────

def test_empty_report_has_no_collections():
    report = DriftReport.from_consistency(ConsistencyReport())
    assert report.drift_count == 0
    assert not report.file_counts
    assert not report.affected_functions
    assert not report.stale_signals
    assert not report.codes


def test_empty_report_passes_default_suite():
    report = DriftReport.from_consistency(ConsistencyReport())
    assert DriftTestSuite().evaluate(report).passed is True
