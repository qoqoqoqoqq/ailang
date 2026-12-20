"""一致性守护：代码变了语义层没跟上 → 报漂移，并定位到具体文件/函数。

对应设计文档：一致性守护（AOCI 增量维护）——作为"AI 维护语义层"的兜底，
防止语义层随代码演化腐烂。

独立校验（arXiv:2607.25431）：增量索引可能"每次更新都报告成功，却返回错误
结果"。因此守护不能只看更新步骤是否成功，必须**重新比对源码实际状态**
（``observed_source_hash`` / ``per_file_observed``）与语义快照。

两种对账模式（向后兼容）：
- 粗粒度（旧）：只传 ``observed_source_hash`` → 整体哈希不等就报漂移。
- 逐文件账本（新，ROADMAP P0「一致性守护升级」）：传 ``per_file_observed``
  （路径→当前独立重算哈希的映射）→ 按文件精确对账，报告受影响函数，
  并区分"正常演化"（无关文件变化不误报）。这正是相对竞品的差异点。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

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
        per_file_observed: dict[str, str] | None = None,
    ) -> ConsistencyReport:
        """独立校验语义层是否与源码实际状态一致。

        ``observed_source_hash`` 是从当前源码**重新独立**计算出的整体指纹；
        ``per_file_observed`` 是逐文件指纹账本（路径→独立重算哈希）。

        提供 ``per_file_observed`` 时走逐文件精确对账（新）；否则退回粗粒度
        整体比对（旧行为）。两者都不提供时用快照自报哈希，等价于"信任快照"。
        """
        if per_file_observed is not None:
            return self._check_ledger(snapshots, per_file_observed)
        return self._check_coarse(snapshots, observed_source_hash)

    # ---- 粗粒度（旧行为，保持兼容） ----

    @staticmethod
    def _check_coarse(
        snapshots: list[SemanticSnapshot],
        observed_source_hash: str | None,
    ) -> ConsistencyReport:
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
                        location=SourceLocation(function=snapshot.function, line=0),
                        fixes=(
                            SuggestedFix(
                                description=(
                                    "regenerate semantic layer from updated source"
                                ),
                                patch="",
                            ),
                        ),
                        metadata={
                            "path": snapshot.source.path,
                            "observed_hash": actual_hash,
                            "recorded_hash": snapshot.semantic_hash,
                            "affected_functions": [snapshot.function],
                            "update_succeeded": snapshot.update_succeeded,
                            "stale_signal": (
                                "update_reported_success_but_drifted"
                                if snapshot.update_succeeded
                                else "update_step_failed"
                            ),
                        },
                    )
                )
        return ConsistencyReport(tuple(drifts))

    # ---- 逐文件账本（新行为） ----

    @staticmethod
    def _check_ledger(
        snapshots: list[SemanticSnapshot],
        per_file_observed: dict[str, str],
    ) -> ConsistencyReport:
        """按文件对账：每个文件一条诊断，带受影响函数与陈旧信号。

        文件在账本中缺失时退回快照自报哈希（不误报）；账本里与语义快照无关的
        文件变化（如 readme.md）被忽略——这就是"区分正常演化"的关键。
        """
        # 按 path 分组，收集每个文件下语义层与观测哈希不一致的函数。
        by_path: dict[str, list[SemanticSnapshot]] = {}
        for snapshot in snapshots:
            observed = per_file_observed.get(
                snapshot.source.path, snapshot.source.content_hash
            )
            if snapshot.semantic_hash != observed:
                by_path.setdefault(snapshot.source.path, []).append(snapshot)

        drifts: list[Diagnostic] = []
        for path, stale_snaps in by_path.items():
            observed_hash = per_file_observed.get(path, stale_snaps[0].source.content_hash)
            recorded_hash = stale_snaps[0].semantic_hash
            affected = [s.function for s in stale_snaps]
            # 只要该文件下有一个函数自报更新成功，就标记"成功但漂移"。
            reported_success = any(s.update_succeeded for s in stale_snaps)
            all_failed = all(not s.update_succeeded for s in stale_snaps)
            signal = (
                "update_step_failed" if all_failed
                else "update_reported_success_but_drifted"
            )
            detail = (
                "update step failed" if all_failed
                else "update reported success but independent file hash changed"
            )
            drifts.append(
                Diagnostic(
                    code=DiagnosticCode.CONSISTENCY_DRIFT,
                    severity=DiagnosticSeverity.ERROR,
                    message=(
                        f"semantic layer stale for {path}: {detail} "
                        f"(observed {observed_hash}, recorded {recorded_hash}); "
                        f"affected functions: {', '.join(affected)}"
                    ),
                    location=SourceLocation(function=affected[0], line=0),
                    fixes=(
                        SuggestedFix(
                            description=(
                                "regenerate semantic layer for affected functions "
                                "from updated source"
                            ),
                            patch="",
                        ),
                    ),
                    metadata={
                        "path": path,
                        "observed_hash": observed_hash,
                        "recorded_hash": recorded_hash,
                        "affected_functions": affected,
                        "update_succeeded": reported_success,
                        "stale_signal": signal,
                    },
                )
            )
        return ConsistencyReport(tuple(drifts))
