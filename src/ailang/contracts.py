"""P0-2 contract verification + auto-repair loop.

Function-level preconditions/postconditions and invariants; verified
automatically after execution, with failures producing structured diagnostics
(reusing P0-1) and feeding a fixer callback to close the loop of
"verify -> counterexample -> AI repair -> re-verify".
Corresponding design doc: contract verification + auto-repair loop
(the Dafny/Lean/AlphaVerus route).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from .diagnostics import (
    Diagnostic,
    DiagnosticCode,
    DiagnosticSeverity,
    SourceLocation,
    SuggestedFix,
)

Predicate = Callable[..., bool]


@dataclass(frozen=True)
class Contract:
    """Semantic contract attached to a host function.

    - preconditions: must hold before the call (receives the function's original arguments)
    - postconditions: must hold after the call (first argument is the result, followed by the original arguments)
    - invariants: invariants (receive the original arguments; checked both before and after)
    """

    function_name: str
    preconditions: Sequence[Predicate] = field(default_factory=tuple)
    postconditions: Sequence[Predicate] = field(default_factory=tuple)
    invariants: Sequence[Predicate] = field(default_factory=tuple)


@dataclass(frozen=True)
class VerificationResult:
    passed: bool
    value: Any = None
    diagnostics: tuple[Diagnostic, ...] = field(default_factory=tuple)


class RepairOutcome(str, Enum):
    FIXED = "fixed"
    UNFIXED = "unfixed"


@dataclass(frozen=True)
class RepairLoopResult:
    outcome: RepairOutcome
    attempts: int
    final_result: VerificationResult
    diagnostics: tuple[Diagnostic, ...] = field(default_factory=tuple)


def _safe_predicate(predicate: Predicate, *args: Any, **kwargs: Any) -> bool:
    """Run a predicate; exceptions count as violations (e.g. host type mismatches)."""
    try:
        return bool(predicate(*args, **kwargs))
    except Exception:
        return False


class ContractVerifier:
    """Runs a function, checks its contract, and produces structured diagnostics."""

    def verify(
        self,
        fn: Callable[..., Any],
        contract: Contract,
        *,
        args: Sequence[Any] = (),
        kwargs: dict[str, Any] | None = None,
    ) -> VerificationResult:
        kwargs = kwargs or {}
        diagnostics: list[Diagnostic] = []

        # 1) Preconditions (before the call)
        if not all(_safe_predicate(p, *args, **kwargs) for p in contract.preconditions):
            diagnostics.append(
                self._violation(contract, "precondition", args, "arguments violated precondition")
            )
            return VerificationResult(False, diagnostics=tuple(diagnostics))

        # 2) Invariants (before the call)
        if not all(_safe_predicate(p, *args, **kwargs) for p in contract.invariants):
            diagnostics.append(
                self._violation(contract, "invariant", args, "invariant violated before call")
            )
            return VerificationResult(False, diagnostics=tuple(diagnostics))

        # 3) Run the host function
        try:
            value = fn(*args, **kwargs)
        except Exception as exc:  # host exceptions also become structured diagnostics
            diagnostics.append(
                self._violation(
                    contract,
                    "execution",
                    args,
                    f"host function raised {type(exc).__name__}: {exc}",
                )
            )
            return VerificationResult(False, diagnostics=tuple(diagnostics))

        # 4) Postconditions (after the call; first positional argument is the result, the rest pass through unchanged)
        if not all(
            _safe_predicate(p, value, *args, **kwargs)
            for p in contract.postconditions
        ):
            diagnostics.append(
                self._violation(
                    contract,
                    "postcondition",
                    args,
                    f"postcondition violated for result={value!r}",
                )
            )
            return VerificationResult(False, value=value, diagnostics=tuple(diagnostics))

        # 5) Invariants (after the call)
        if not all(_safe_predicate(p, *args, **kwargs) for p in contract.invariants):
            diagnostics.append(
                self._violation(contract, "invariant", args, "invariant violated after call")
            )
            return VerificationResult(False, value=value, diagnostics=tuple(diagnostics))

        return VerificationResult(True, value=value)

    def repair(
        self,
        fn: Callable[..., Any],
        contract: Contract,
        *,
        args: Sequence[Any] = (),
        kwargs: dict[str, Any] | None = None,
        fixer: Callable[[tuple[Diagnostic, ...], Callable[..., Any]], Callable[..., Any]],
        max_attempts: int = 5,
    ) -> RepairLoopResult:
        """Auto-repair loop: verification fails -> hand diagnostics to the fixer -> re-verify."""
        current = fn
        last_result = VerificationResult(False)
        last_diags: tuple[Diagnostic, ...] = ()
        fixes_applied = 0

        for _ in range(max_attempts):
            last_result = self.verify(current, contract, args=args, kwargs=kwargs)
            if last_result.passed:
                return RepairLoopResult(RepairOutcome.FIXED, fixes_applied, last_result)
            last_diags = last_result.diagnostics
            current = fixer(last_diags, current)
            fixes_applied += 1

        return RepairLoopResult(
            RepairOutcome.UNFIXED, fixes_applied, last_result, last_diags
        )

    @staticmethod
    def _violation(
        contract: Contract,
        kind: str,
        args: Sequence[Any],
        message: str,
    ) -> Diagnostic:
        return Diagnostic(
            code=DiagnosticCode.CONTRACT_VIOLATION,
            severity=DiagnosticSeverity.ERROR,
            message=f"{kind}: {message}",
            location=SourceLocation(function=contract.function_name, line=0),
            fixes=(
                SuggestedFix(
                    description=f"adjust implementation or {kind} to satisfy contract",
                    patch="",
                ),
            ),
        )
