"""P1-1 不确定性量化：义务三态 + 置信度 + 审核队列。

对应设计文档：不确定性量化（Quasar conformal prediction）——在 P0-5 的
**义务三态基础上**，用置信度给"运行时检查 / 仅假定"的义务附加不确定性，
审核界面只高亮低置信或"仅假定"处。

衔接 P0-5（2026-12-19 修订）：标记不再自由浮动，必须绑定到一条
``Obligation``；"已证明"的义务不允许带不确定性标记。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .trust import Obligation, ObligationState


class Confidence(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass(frozen=True)
class UncertaintyMarker:
    """AI 对某条义务的不确定性声明。

    ``obligation`` 必须是 ``RUNTIME_CHECK`` 或 ``ASSUMED``——已证明的义务
    没有不确定性可言。
    """

    function: str
    obligation: Obligation
    reason: str
    confidence: Confidence

    def __post_init__(self) -> None:
        if self.obligation.state == ObligationState.PROVED:
            raise ValueError(
                "a proved obligation cannot carry uncertainty; "
                "only RUNTIME_CHECK / ASSUMED obligations can"
            )

    @property
    def is_low_confidence(self) -> bool:
        return self.confidence == Confidence.LOW


class ReviewQueue:
    """人审核时只看重点项，避免被大量高置信内容淹没。

    高亮规则（依据三态）：
    - "仅假定"义务无论置信度高低都高亮（它是三态里的审核重点）；
    - 低置信度的"运行时检查"义务高亮；
    - 高置信度的"运行时检查"义务不高亮。
    """

    def __init__(self) -> None:
        self._markers: list[UncertaintyMarker] = []

    def add(self, marker: UncertaintyMarker) -> None:
        self._markers.append(marker)

    def highlights(self) -> list[UncertaintyMarker]:
        return [
            m
            for m in self._markers
            if m.obligation.state == ObligationState.ASSUMED or m.is_low_confidence
        ]
