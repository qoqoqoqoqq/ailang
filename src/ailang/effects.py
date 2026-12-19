"""P0-3 Effect 标注：副作用显式化、访问控制、自动并行分析。

对应设计文档：Effect 标注（Quasar, COLM 2026）——显式标注副作用，
一眼看出函数会不会改数据库/发网络请求；支持访问控制与自动并行。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from .diagnostics import (
    Diagnostic,
    DiagnosticCode,
    DiagnosticSeverity,
    SourceLocation,
    SuggestedFix,
)


class Effect(str, Enum):
    """可观察的副作用类别。"""

    PURE = "PURE"
    READ_FILE = "READ_FILE"
    WRITE_FILE = "WRITE_FILE"
    NETWORK = "NETWORK"
    DATABASE = "DATABASE"
    TOOL_CALL = "TOOL_CALL"


# 冲突集：两个函数若都含这些 effect 之一，则不能安全并行。
_CONFLICTING_EFFECTS = frozenset({Effect.WRITE_FILE, Effect.DATABASE, Effect.TOOL_CALL})


@dataclass(frozen=True)
class EffectAnnotation:
    """附着在宿主函数上的副作用声明。"""

    function_name: str
    effects: frozenset[Effect] = field(default_factory=frozenset)

    def __init__(self, function_name: str, effects: set[Effect] | frozenset[Effect]):
        object.__setattr__(self, "function_name", function_name)
        object.__setattr__(self, "effects", frozenset(effects))

    @property
    def is_pure(self) -> bool:
        return not self.effects or self.effects == {Effect.PURE}


@dataclass(frozen=True)
class EffectCheckResult:
    allowed: bool
    diagnostics: tuple[Diagnostic, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class EffectConflict:
    """两个函数之间的 effect 冲突。"""

    function_a: str
    function_b: str
    effect: Effect


@dataclass(frozen=True)
class ParallelPlan:
    can_parallel: bool
    conflicts: tuple[EffectConflict, ...] = field(default_factory=tuple)


class EffectChecker:
    """检查 effect 是否越权，并分析函数能否并行。"""

    def __init__(self, policy: dict[str, DiagnosticSeverity] | None = None):
        # policy: effect 名 → 严重度；未在 policy 中的 effect 默认不拦截。
        self._policy = policy or {}

    def check(
        self,
        annotation: EffectAnnotation,
        observed_effects: set[Effect] | frozenset[Effect],
    ) -> EffectCheckResult:
        diagnostics: list[Diagnostic] = []

        for effect in observed_effects:
            if effect in annotation.effects:
                continue  # 已声明，允许
            severity = self._policy.get(effect.value)
            if severity is None:
                continue  # 策略未覆盖，默认允许
            if severity == DiagnosticSeverity.INFO:
                continue
            suggested = (
                f"declare {effect.value} in EffectAnnotation or remove the side effect"
            )
            diagnostics.append(
                Diagnostic(
                    code=DiagnosticCode.EFFECT_VIOLATION,
                    severity=severity,
                    message=(
                        f"function '{annotation.function_name}' performs "
                        f"undeclared effect {effect.value}"
                    ),
                    location=SourceLocation(function=annotation.function_name, line=0),
                    fixes=(SuggestedFix(description=suggested),),
                )
            )

        return EffectCheckResult(not diagnostics, tuple(diagnostics))

    def plan_parallel(self, annotations: list[EffectAnnotation]) -> ParallelPlan:
        """任意两函数若共享冲突 effect，则整体不能并行。"""
        conflicts: list[EffectConflict] = []
        for i, a in enumerate(annotations):
            for b in annotations[i + 1 :]:
                shared = (a.effects & b.effects) & _CONFLICTING_EFFECTS
                for effect in sorted(shared, key=lambda e: e.value):
                    conflicts.append(
                        EffectConflict(a.function_name, b.function_name, effect)
                    )
        return ParallelPlan(not conflicts, tuple(conflicts))
