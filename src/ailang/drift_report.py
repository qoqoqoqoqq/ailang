"""Drift visualization architecture (ROADMAP P1-3).

Borrow Evidently's three-layer architecture, structure only, no library
(its numeric drift algorithms do not apply to code semantics):

1. **Report**: :class:`DriftReport` — a frozen summary of one consistency
   check, built from :class:`~ailang.consistency.ConsistencyReport`, with
   per-file drift counts, affected functions, stale signals, and an optional
   timestamp.
2. **Test Suite**: :class:`DriftTestSuite` — a set of reproducible drift
   assertions/thresholds; ``evaluate`` returns a deterministic
   :class:`TestResult` (pass/fail + reason).
3. **Monitoring UI**: :class:`DriftTimeline` accumulates historical drift;
   ``render_timeline_markdown`` renders a readable, diffable Markdown table;
   :func:`as_sarif_subset` emits a SARIF subset for editors/LSP viewers to
   reuse.

Stdlib only; no dependency on Evidently or any third-party library.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .consistency import ConsistencyReport
from .diagnostics import DiagnosticCode, DiagnosticSeverity

# SARIF severity mapping: ERROR→error, WARNING→warning, others (INFO)→note.
_SEVERITY_TO_LEVEL = {
    DiagnosticSeverity.ERROR: "error",
    DiagnosticSeverity.WARNING: "warning",
    DiagnosticSeverity.INFO: "note",
}


@dataclass(frozen=True)
class DriftReport:
    """Drift summary of one check (frozen, hashable, comparable).

    ``file_counts`` / ``affected_functions`` / ``stale_signals`` / ``codes``
    all store immutable collections as tuples for determinism and diffability.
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
        """Build from a real guard report; counts grouped by path, remaining
        fields flattened in diagnostic order."""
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
        """Serialize into a flat dict (list fields for easy JSON encoding)."""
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
    """Result of one drift assertion: pass/fail plus a human-readable reason."""

    # Prevent pytest from collecting this imported class (name starts with
    # "Test") as a test class.
    __test__ = False

    passed: bool
    reason: str


@dataclass(frozen=True)
class DriftTestSuite:
    """Reproducible drift assertions/thresholds (frozen; evaluate is side-effect free)."""

    fail_on_any_drift: bool = False
    max_drifts: int | None = None

    def evaluate(self, report: DriftReport) -> TestResult:
        """Assert the report against the configured thresholds, returning a
        deterministic pass/fail with a reason."""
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
    """Historical drift timeline: sorted by the ``at_utc`` string (ISO order);
    append returns a new instance."""

    _entries: tuple[DriftReport, ...] = field(default_factory=tuple)

    @property
    def entries(self) -> tuple[DriftReport, ...]:
        return self._entries

    def append(self, report: DriftReport) -> DriftTimeline:
        """Append a report and sort stably by at_utc (the original instance is
        not modified)."""
        merged = self._entries + (report,)
        ordered = tuple(sorted(merged, key=lambda r: r.at_utc))
        return DriftTimeline(ordered)


def render_timeline_markdown(timeline: DriftTimeline) -> str:
    """Render the timeline into a readable, diffable Markdown table
    (deterministic)."""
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
    """Convert the guard report into a SARIF 2.1.0 subset for editors/LSP
    viewers to reuse.

    Each result carries ``ruleId`` (diagnostic code), ``level`` (severity
    mapping), and
    ``locations[].physicalLocation.artifactLocation.uri`` (file path).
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
