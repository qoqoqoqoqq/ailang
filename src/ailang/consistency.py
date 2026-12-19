"""P1-2 一致性守护：代码变了语义层没跟上 → 报漂移。

对应设计文档：一致性守护（AOCI 增量维护）——作为"AI 维护语义层"的兜底，
防止语义层随代码演化腐烂。

独立校验（arXiv:2607.25431）：增量索引可能"每次更新都报告成功，却返回错误
结果"。因此守护不能只看更新步骤是否成功，必须**重新比对源码实际状态**
（``observed_source_hash``）与语义快照。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .diagnostics import (
    Diagnostic,
    DiagnosticCode,
    DiagnosticSeverity,
    SourceLocation,
    SuggestedFix,
)


@dataclass(frozen=True)
class SourceFingerprint:
    path: str
    content_hash: str


@dataclass(frozen=True)
class SemanticSnapshot:
    function: str
    semantic_hash: str
    source: SourceFingerprint
    update_succeeded: bool = True


@dataclass(frozen=True)
class ConsistencyReport:
    drifts: tuple[Diagnostic, ...] = field(default_factory=tuple)

    @property
    def has_drift(self) -> bool:
        return bool(self.drifts)


class ConsistencyGuard:
    """比对语义快照与源码指纹，检测语义层是否落后于代码。"""

    def check(
        self,
        snapshots: list[SemanticSnapshot],
        *,
        observed_source_hash: str | None = None,
    ) -> ConsistencyReport:
        """独立校验语义层是否与源码实际状态一致。

        ``observed_source_hash`` 是从当前源码**重新独立**计算出的指纹；
        提供时优先用它，而不是快照里自报的 ``source.content_hash``。
        """
        drifts: list[Diagnostic] = []

        for snapshot in snapshots:
            actual_hash = observed_source_hash or snapshot.source.content_hash
            # 独立校验：即便更新步骤报告成功，只要重新比对发现哈希不一致就报漂移。
            if snapshot.semantic_hash != actual_hash:
                detail = (
                    f"independent source hash mismatch "
                    f"(expected {actual_hash}, semantic {snapshot.semantic_hash})"
                    if snapshot.update_succeeded
                    else "semantic update step did not succeed"
                )
                drifts.append(
                    Diagnostic(
                        code=DiagnosticCode.CONSISTENCY_DRIFT,
                        severity=DiagnosticSeverity.ERROR,
                        message=(
                            f"function '{snapshot.function}' semantic layer is stale "
                            f"relative to {snapshot.source.path}: {detail}"
                        ),
                        location=SourceLocation(
                            function=snapshot.function, line=0
                        ),
                        fixes=(
                            SuggestedFix(
                                description=(
                                    "regenerate semantic layer from updated source"
                                ),
                                patch="",
                            ),
                        ),
                    )
                )

        return ConsistencyReport(tuple(drifts))
