"""P0-5 contract trust mechanism.

The design doc (2026-12-19, "External Verification and Revision") requires:
- contracts and implementations are generated in **separate steps**; a contract
  generated in the same step cannot be trusted directly;
- contracts must be **cross-validated by tests**;
- every contract obligation carries one of three states:
  **proved / runtime-checked / assumed**, replacing the former binary
  ``UNVERIFIED`` split;
- **vacuous contracts** (satisfied by any implementation) trigger a vacuity alert.

Strict mode forbids "assumed" obligations (ERROR); lenient mode keeps a
WARNING so the review UI can highlight them.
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


class ObligationState(str, Enum):
    """Trust states of contract obligations (three states)."""

    PROVED = "proved"  # proved: passed static verification
    RUNTIME_CHECK = "runtime_check"  # runtime-checked: must be asserted at execution time
    ASSUMED = "assumed"  # assumed: no evidence; requires human review


@dataclass(frozen=True)
class Obligation:
    """A single contract obligation and its trust state."""

    name: str
    state: ObligationState

    @property
    def is_proved(self) -> bool:
        return self.state == ObligationState.PROVED

    @property
    def needs_runtime_check(self) -> bool:
        return self.state == ObligationState.RUNTIME_CHECK

    @property
    def is_assumed(self) -> bool:
        return self.state == ObligationState.ASSUMED


@dataclass(frozen=True)
class ContractSource:
    """A contract's origin and trust preconditions.

    - ``generated_in_separate_step``: whether the contract was generated in a separate step from the implementation (must be true).
    - ``cross_validated``: whether the contract was cross-validated by tests (must be true).
    - ``vacuous``: whether the contract is vacuous (satisfied by any implementation).
    """

    function: str
    obligations: tuple[Obligation, ...] = field(default_factory=tuple)
    generated_in_separate_step: bool = True
    cross_validated: bool = True
    vacuous: bool = False

    def __init__(
        self,
        function: str,
        obligations: tuple[Obligation, ...] | list[Obligation] = (),
        *,
        generated_in_separate_step: bool = True,
        cross_validated: bool = True,
        vacuous: bool = False,
    ) -> None:
        object.__setattr__(self, "function", function)
        object.__setattr__(self, "obligations", tuple(obligations))
        object.__setattr__(
            self, "generated_in_separate_step", generated_in_separate_step
        )
        object.__setattr__(self, "cross_validated", cross_validated)
        object.__setattr__(self, "vacuous", vacuous)


@dataclass(frozen=True)
class TrustCheckResult:
    trusted: bool
    diagnostics: tuple[Diagnostic, ...] = field(default_factory=tuple)


class TrustChecker:
    """Checks whether a contract satisfies the contract-trust preconditions."""

    def __init__(self, *, strict: bool = True) -> None:
        self.strict = strict

    def check(self, contract: ContractSource) -> TrustCheckResult:
        diagnostics: list[Diagnostic] = []
        assumed_severity = (
            DiagnosticSeverity.ERROR if self.strict else DiagnosticSeverity.WARNING
        )

        if not contract.generated_in_separate_step:
            diagnostics.append(
                self._diag(
                    contract,
                    "contract and implementation generated in the same step; "
                    "generate them in separate steps",
                    DiagnosticSeverity.ERROR,
                )
            )

        if not contract.cross_validated:
            diagnostics.append(
                self._diag(
                    contract,
                    "contract has not been cross-validated by tests",
                    DiagnosticSeverity.ERROR,
                )
            )

        if contract.vacuous:
            diagnostics.append(
                self._diag(
                    contract,
                    "vacuous contract: satisfied by any implementation",
                    DiagnosticSeverity.ERROR,
                    code=DiagnosticCode.VACUOUS_CONTRACT,
                )
            )

        for obligation in contract.obligations:
            if obligation.is_assumed:
                diagnostics.append(
                    self._diag(
                        contract,
                        f"obligation '{obligation.name}' is only assumed",
                        assumed_severity,
                    )
                )

        errors = [d for d in diagnostics if d.severity == DiagnosticSeverity.ERROR]
        return TrustCheckResult(not errors, tuple(diagnostics))

    @staticmethod
    def _diag(
        contract: ContractSource,
        message: str,
        severity: DiagnosticSeverity,
        *,
        code: DiagnosticCode = DiagnosticCode.CONTRACT_UNTRUSTED,
    ) -> Diagnostic:
        return Diagnostic(
            code=code,
            severity=severity,
            message=f"function '{contract.function}': {message}",
            location=SourceLocation(function=contract.function, line=0),
            fixes=(
                SuggestedFix(description="restore contract trust before accepting it"),
            ),
        )
