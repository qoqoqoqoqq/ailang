"""漂移可视化架构（ROADMAP P1-3）。

借鉴 Evidently 的三层架构，只借结构不引库（其数值漂移算法不适用于代码语义）：

1. **Report**：:class:`DriftReport` —— 一次一致性检查的冻结汇总，从
   :class:`~ailang.consistency.ConsistencyReport` 构造，带每文件漂移计数、
   受影响函数、陈旧信号与可选时间戳。
2. **Test Suite**：:class:`DriftTestSuite` —— 一组可复现的漂移断言/阈值，
   ``evaluate`` 返回确定性的 :class:`TestResult`（pass/fail + 理由）。
3. **监控 UI**：:class:`DriftTimeline` 累积历史漂移，``render_timeline_markdown``
   渲染成可读、可 diff 的 Markdown 表格；:func:`as_sarif_subset` 对齐 SARIF
   子集，供编辑器/LSP 查看器复用。

全部只用 stdlib，不依赖 Evidently 或任何第三方库。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .consistency import ConsistencyReport
from .diagnostics import DiagnosticCode, DiagnosticSeverity

# SARIF 严重度映射：ERROR→error、WARNING→warning、其余（INFO）→note。
_SEVERITY_TO_LEVEL = {
    DiagnosticSeverity.ERROR: "error",
    DiagnosticSeverity.WARNING: "warning",
    DiagnosticSeverity.INFO: "note",
}


@dataclass(frozen=True)
class DriftReport:
    """一次检查的漂移汇总（冻结、可哈希、可比较）。

    ``file_counts`` / ``affected_functions`` / ``stale_signals`` / ``codes``
    都用 tuple 存不可变集合，保证确定性与可 diff。
    """

    drift_count: int = 0
    file_counts: tuple[tuple[str, int], ...] = ()
    affected_functions: tuple[str, ...] = ()
    stale_signals: tuple[str, ...] = ()
    codes: tuple[str, ...] = ()
    at_utc: str = ""

    @classmethod
    def from_consistency(
        cls, report: ConsistencyReport, *, at_utc: str = ""
    ) -> DriftReport:
        """从真实守护报告构造；按 path 分组计数，其余字段按诊断顺序展平。"""
        counts: dict[str, int] = {}
        affected: list[str] = []
        signals: list[str] = []
        codes: list[str] = []
        for diag in report.drifts:
            meta = diag.metadata
            path = meta.get("path", "")
            counts[path] = counts.get(path, 0) + 1
            for fn in meta.get("affected_functions", ()) or ():
                affected.append(fn)
            stale = meta.get("stale_signal")
            if stale:
                signals.append(stale)
            codes.append(diag.code.value)
        file_counts = tuple(sorted(counts.items()))
        return cls(
            drift_count=len(report.drifts),
            file_counts=file_counts,
            affected_functions=tuple(affected),
            stale_signals=tuple(signals),
            codes=tuple(codes),
            at_utc=at_utc,
        )

    def to_dict(self) -> dict[str, Any]:
        """序列化为扁平 dict（list 字段便于 JSON 化）。"""
        return {
            "at_utc": self.at_utc,
            "drift_count": self.drift_count,
            "file_counts": dict(self.file_counts),
            "affected_functions": list(self.affected_functions),
            "stale_signals": list(self.stale_signals),
            "codes": list(self.codes),
        }


@dataclass(frozen=True)
class TestResult:
    """一次漂移断言的结果：是否通过 + 人类可读理由。"""

    # 防止 pytest 把名字以 Test 开头的导入类当作测试类收集。
    __test__ = False

    passed: bool
    reason: str


@dataclass(frozen=True)
class DriftTestSuite:
    """可复现的漂移断言/阈值（冻结，evaluate 无副作用）。"""

    fail_on_any_drift: bool = False
    max_drifts: int | None = None

    def evaluate(self, report: DriftReport) -> TestResult:
        """按配置断言报告，返回确定性的 pass/fail 与理由。"""
        if self.fail_on_any_drift and report.drift_count:
            codes = ", ".join(report.codes) or "CONSISTENCY_DRIFT"
            return TestResult(
                passed=False,
                reason=(
                    f"fail_on_any_drift: {report.drift_count} drift(s) "
                    f"with code(s) {codes}"
                ),
            )
        if self.max_drifts is not None and report.drift_count > self.max_drifts:
            return TestResult(
                passed=False,
                reason=(
                    f"drift count {report.drift_count} exceeds max_drifts "
                    f"{self.max_drifts}"
                ),
            )
        return TestResult(
            passed=True,
            reason=f"no drift threshold violated (count={report.drift_count})",
        )


@dataclass(frozen=True)
class DriftTimeline:
    """历史漂移时间线：按 ``at_utc`` 字符串 ISO 排序，append 返回新实例。"""

    _entries: tuple[DriftReport, ...] = field(default_factory=tuple)

    @property
    def entries(self) -> tuple[DriftReport, ...]:
        return self._entries

    def append(self, report: DriftReport) -> DriftTimeline:
        """加入一条报告并按 at_utc 稳定排序（不修改原实例）。"""
        merged = self._entries + (report,)
        ordered = tuple(sorted(merged, key=lambda r: r.at_utc))
        return DriftTimeline(ordered)


def render_timeline_markdown(timeline: DriftTimeline) -> str:
    """把时间线渲染成可读、可 diff 的 Markdown 表格（确定性）。"""
    if not timeline.entries:
        return "# 漂移时间线\n\n暂无漂移记录。\n"
    lines = [
        "# 漂移时间线",
        "",
        "| 时间 | 文件 | 受影响函数 | 信号 |",
        "| --- | --- | --- | --- |",
    ]
    for entry in timeline.entries:
        files = ", ".join(name for name, _ in entry.file_counts)
        functions = ", ".join(entry.affected_functions)
        signals = ", ".join(entry.stale_signals)
        lines.append(
            f"| {entry.at_utc} | {files} | {functions} | {signals} |"
        )
    return "\n".join(lines) + "\n"


def as_sarif_subset(report: ConsistencyReport) -> dict[str, Any]:
    """把守护报告转成 SARIF 2.1.0 子集，供编辑器/LSP 查看器复用。

    每条 result 含 ``ruleId``（诊断码）、``level``（严重度映射）、
    ``locations[].physicalLocation.artifactLocation.uri``（文件路径）。
    """
    results: list[dict[str, Any]] = []
    for diag in report.drifts:
        path = diag.metadata.get("path", "")
        results.append(
            {
                "ruleId": diag.code.value,
                "level": _SEVERITY_TO_LEVEL.get(diag.severity, "note"),
                "message": {"text": diag.message},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": path},
                        }
                    }
                ],
            }
        )
    return {
        "version": "2.1.0",
        "runs": [{"results": results}],
    }
