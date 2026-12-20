"""P0-3 Effect annotations: explicit side effects, access control, automatic parallelism analysis.

Corresponding design doc: effect annotations (Quasar, COLM 2026) — side
effects are declared explicitly so you can tell at a glance whether a function
touches the database or the network; supports access control and automatic
parallelization.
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
    """Observable side-effect categories."""

    PURE = "PURE"
    READ_FILE = "READ_FILE"
    WRITE_FILE = "WRITE_FILE"
    NETWORK = "NETWORK"
    DATABASE = "DATABASE"
    TOOL_CALL = "TOOL_CALL"


# Conflict set: two functions that both include one of these effects cannot be safely parallelized.
_CONFLICTING_EFFECTS = frozenset({Effect.WRITE_FILE, Effect.DATABASE, Effect.TOOL_CALL})


@dataclass(frozen=True)
class EffectAnnotation:
    """Side-effect declaration attached to a host function."""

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
    """An effect conflict between two functions."""

    function_a: str
    function_b: str
    effect: Effect


@dataclass(frozen=True)
class ParallelPlan:
    can_parallel: bool
    conflicts: tuple[EffectConflict, ...] = field(default_factory=tuple)


class EffectChecker:
    """Checks for undeclared (unauthorized) effects and analyzes whether functions can run in parallel."""

    def __init__(self, policy: dict[str, DiagnosticSeverity] | None = None):
        # policy: effect name -> severity; effects not present in the policy are allowed by default.
        self._policy = policy or {}

    def check(
        self,
        annotation: EffectAnnotation,
        observed_effects: set[Effect] | frozenset[Effect],
    ) -> EffectCheckResult:
        diagnostics: list[Diagnostic] = []

        for effect in observed_effects:
            if effect in annotation.effects:
                continue  # declared; allowed
            severity = self._policy.get(effect.value)
            if severity is None:
                continue  # not covered by the policy; allowed by default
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
        """If any two functions share a conflicting effect, the whole set cannot run in parallel."""
        conflicts: list[EffectConflict] = []
        for i, a in enumerate(annotations):
            for b in annotations[i + 1 :]:
                shared = (a.effects & b.effects) & _CONFLICTING_EFFECTS
                for effect in sorted(shared, key=lambda e: e.value):
                    conflicts.append(
                        EffectConflict(a.function_name, b.function_name, effect)
                    )
        return ParallelPlan(not conflicts, tuple(conflicts))
