"""P2-4 语义演化历史：记录设计决策的版本与理由。

对应设计文档：语义演化历史（由 ASE 2026"注释过时误导"推导）——
让 AI 理解"为什么这么设计"，而非只看当前状态。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DecisionRecord:
    function: str
    version: int
    decision: str
    reason: str


class EvolutionHistory:
    """按函数记录决策历史，按版本号排序，供 AI 理解决策缘由。"""

    def __init__(self) -> None:
        self._records: list[DecisionRecord] = []

    def record(self, record: DecisionRecord) -> None:
        self._records.append(record)

    def for_function(self, function: str) -> list[DecisionRecord]:
        records = [r for r in self._records if r.function == function]
        return sorted(records, key=lambda r: r.version)
