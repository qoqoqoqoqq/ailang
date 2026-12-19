"""实验指标：解决率、定位准确率（IoU）、token 成本。

设计文档方法学要求：
- A/B 对比固定模型与 agent，任务成对，指标事先定义；
- 换模型后重测——记录带 model 字段，可按模型分组对比；
- 语义层本身占 token，B 组的 token 成本必须包含它（不能只算"任务输入"）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ExperimentRecord:
    """单条实验记录：一个任务在一个实验组的一次运行。"""

    task_id: str
    group: str  # "A" = 无语义层；"B" = 有语义层
    passed: bool
    located: frozenset[str] = field(default_factory=frozenset)
    input_tokens: int = 0
    output_tokens: int = 0
    expected: frozenset[str] = field(default_factory=frozenset)
    model: str = ""

    def __init__(
        self,
        task_id: str,
        group: str,
        passed: bool,
        located: set[str] | frozenset[str],
        input_tokens: int,
        output_tokens: int,
        *,
        expected: set[str] | frozenset[str] = frozenset(),
        model: str = "",
    ) -> None:
        object.__setattr__(self, "task_id", task_id)
        object.__setattr__(self, "group", group)
        object.__setattr__(self, "passed", passed)
        object.__setattr__(self, "located", frozenset(located))
        object.__setattr__(self, "input_tokens", input_tokens)
        object.__setattr__(self, "output_tokens", output_tokens)
        object.__setattr__(self, "expected", frozenset(expected))
        object.__setattr__(self, "model", model)

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "group": self.group,
            "passed": self.passed,
            "located": sorted(self.located),
            "expected": sorted(self.expected),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "model": self.model,
        }


@dataclass(frozen=True)
class MetricsSummary:
    task_count: int
    solve_rate: float
    mean_location_iou: float | None
    total_tokens: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_count": self.task_count,
            "solve_rate": round(self.solve_rate, 4),
            "mean_location_iou": (
                round(self.mean_location_iou, 4)
                if self.mean_location_iou is not None
                else None
            ),
            "total_tokens": self.total_tokens,
        }


def set_iou(a: set[str] | frozenset[str], b: set[str] | frozenset[str]) -> float:
    """集合 Jaccard 相似度；两个集合都空时视为完全一致（1.0）。"""
    a, b = frozenset(a), frozenset(b)
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def aggregate(records: list[ExperimentRecord]) -> MetricsSummary:
    """汇总一组记录。仅对提供了 expected 的记录计算平均定位 IoU。"""
    count = len(records)
    solve_rate = sum(1 for r in records if r.passed) / count if count else 0.0
    ious = [
        set_iou(r.located, r.expected) for r in records if r.expected
    ]
    mean_iou = sum(ious) / len(ious) if ious else None
    total_tokens = sum(r.total_tokens for r in records)
    return MetricsSummary(count, solve_rate, mean_iou, total_tokens)


def compare_groups(records: list[ExperimentRecord]) -> dict[str, Any]:
    """按组对比：解决率差、定位差、token 差。

    返回的 token 统计是**实际发生的总量**——B 组输入里已经包含语义层 token，
    所以差值就是语义层的净成本，不需要额外调整。
    支持任意组名（A/B2/B…）；solve_rate_delta 等 B 相关字段以完整语义层组
    （"B"）为基准，缺该组时取字典序最大的组。
    """
    groups: dict[str, list[ExperimentRecord]] = {}
    for r in records:
        groups.setdefault(r.group, []).append(r)

    summaries = {g: aggregate(items) for g, items in groups.items()}
    base_key = "B" if "B" in summaries else (max(summaries) if summaries else "B")
    a = summaries.get("A", MetricsSummary(0, 0.0, None, 0))
    b = summaries.get(base_key, MetricsSummary(0, 0.0, None, 0))
    return {
        **{g: s.to_dict() for g, s in summaries.items()},
        "solve_rate_delta": round(b.solve_rate - a.solve_rate, 4),
        "token_delta": b.total_tokens - a.total_tokens,
        "mean_location_iou_delta": (
            round((b.mean_location_iou or 0.0) - (a.mean_location_iou or 0.0), 4)
            if a.mean_location_iou is not None and b.mean_location_iou is not None
            else None
        ),
    }
