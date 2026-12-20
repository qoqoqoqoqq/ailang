"""Contract trust hardening (ROADMAP P1-1): Onus-style three-state ledger
+ two-level vacuity + anti-cheating.

Three techniques borrowed from research §2, structure only, no new dependencies:

- **Onus-style three-state ledger fields**: each obligation emits
  ``{state, reason, location, verifier, last_verified_env}``. The state is
  ``checked`` / ``skipped`` / ``unknown``, strictly distinguishing
  "verified with evidence", "explicitly skipped", and "no verification
  environment at all". A missing verification environment is **never**
  counted as proved/checked — this module's most important honesty floor.
- **Two-level vacuity**: ``total`` (a contract with no obligations, satisfied
  by any implementation) and ``partial`` (an obligation explicitly marked as
  vacuous, e.g. "vacuous-any-implementation").
- **Anti-cheating filter**: when a contract is weakened (an obligation
  downgraded PROVED→ASSUMED, or an obligation deleted), ``CONTRACT_WEAKENED``
  is reported, so a "fix" cannot sneak through by relaxing the contract.

All APIs are purely functional (frozen dataclass + tuple): reproducible,
diffable, and side-effect free.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Mapping

from .diagnostics import (
    Diagnostic,
    DiagnosticCode,
    DiagnosticSeverity,
    SourceLocation,
    SuggestedFix,
)
from .trust import (
    ContractSource,
    Obligation,
    ObligationState,
    TrustCheckResult,
    TrustChecker,
)


class LedgerState(str, Enum):
    """Ledger reconciliation state: the availability of a verification
    environment determines the state, not the obligation's own claim."""

    CHECKED = "checked"    # A verification environment exists and the obligation was verified in it
    SKIPPED = "skipped"    # Explicitly marked as skipped (environment value is None)
    UNKNOWN = "unknown"    # No verification environment info — never counted as proved/checked


@dataclass(frozen=True)
class ObligationLedgerEntry:
    """Ledger entry for a single obligation (fixed fields, immutable)."""

    state: LedgerState
    reason: str
    location: SourceLocation
    verifier: str
    last_verified_env: str | None


@dataclass(frozen=True)
class LedgerResult:
    """Ledger reconciliation result for one contract: entries + three-state counts."""

    entries: tuple[ObligationLedgerEntry, ...] = field(default_factory=tuple)
    counts: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        return {
            "entries": [
                {
                    "state": e.state.value,
                    "reason": e.reason,
                    "location": e.location.to_dict(),
                    "verifier": e.verifier,
                    "last_verified_env": e.last_verified_env,
                }
                for e in self.entries
            ],
            "counts": dict(self.counts),
        }


def reconcile(
    contract: ContractSource,
    verifier_environments: Mapping[str, str | None],
) -> LedgerResult:
    """Reconcile each obligation against its verification environment,
    returning a ledger with a fixed structure.

    ``verifier_environments`` maps ``obligation name -> verification
    environment identifier``:

    - A string value (e.g. ``"ci"``) → ``CHECKED``, recording that environment;
    - An explicit ``None`` → ``SKIPPED``;
    - Missing key → ``UNKNOWN``; **even a PROVED obligation is not counted as
      verified**.
    """
    entries: list[ObligationLedgerEntry] = []
    for obligation in contract.obligations:
        name = obligation.name
        location = SourceLocation(function=contract.function, line=0)
        if name not in verifier_environments:
            entries.append(
                ObligationLedgerEntry(
                    state=LedgerState.UNKNOWN,
                    reason=(
                        f"no verifier environment recorded for obligation '{name}'; "
                        "declared state is not evidence"
                    ),
                    location=location,
                    verifier="TrustChecker",
                    last_verified_env=None,
                )
            )
            continue
        env = verifier_environments[name]
        if env is None:
            entries.append(
                ObligationLedgerEntry(
                    state=LedgerState.SKIPPED,
                    reason=f"verification of obligation '{name}' was explicitly skipped",
                    location=location,
                    verifier="TrustChecker",
                    last_verified_env=None,
                )
            )
            continue
        entries.append(
            ObligationLedgerEntry(
                state=LedgerState.CHECKED,
                reason=(
                    f"obligation '{name}' verified in environment '{env}' "
                    f"(declared state: {obligation.state.value})"
                ),
                location=location,
                verifier="TrustChecker",
                last_verified_env=env,
            )
        )
    counts = {
        "checked": sum(e.state == LedgerState.CHECKED for e in entries),
        "skipped": sum(e.state == LedgerState.SKIPPED for e in entries),
        "unknown": sum(e.state == LedgerState.UNKNOWN for e in entries),
    }
    return LedgerResult(entries=tuple(entries), counts=counts)


def _vacuity_diags(
    contract: ContractSource, message: str, *, vacuum_kind: str
) -> list[Diagnostic]:
    return [
        Diagnostic(
            code=DiagnosticCode.VACUOUS_CONTRACT,
            severity=DiagnosticSeverity.ERROR,
            message=f"function '{contract.function}': {message}",
            location=SourceLocation(function=contract.function, line=0),
            fixes=(
                SuggestedFix(
                    description="add meaningful, checkable obligations to the contract"
                ),
            ),
            metadata={"vacuum_kind": vacuum_kind},
        )
    ]


def check_vacuity(contract: ContractSource) -> list[Diagnostic]:
    """Two-level vacuity: a contract with no obligations at all → total;
    containing an explicitly vacuous obligation → partial."""
    if contract.vacuous or not contract.obligations:
        return _vacuity_diags(
            contract, "vacuous contract: satisfied by any implementation",
            vacuum_kind="total",
        )
    for obligation in contract.obligations:
        if "vacuous" in obligation.name.lower():
            return _vacuity_diags(
                contract,
                f"obligation '{obligation.name}' is vacuous (any implementation satisfies it)",
                vacuum_kind="partial",
            )
    return []


def detect_weakening(
    before: ContractSource, after: ContractSource
) -> list[Diagnostic]:
    """Anti-cheating: flag when a contract is weakened within a fix loop.

    Two kinds of weakening:

    1. A same-named obligation downgraded (PROVED/RUNTIME_CHECK → ASSUMED);
    2. An obligation deleted (present in the old contract, absent in the new).
    """
    rank = {
        ObligationState.PROVED: 3,
        ObligationState.RUNTIME_CHECK: 2,
        ObligationState.ASSUMED: 1,
    }
    after_by_name = {o.name: o for o in after.obligations}
    diags: list[Diagnostic] = []
    for old in before.obligations:
        new = after_by_name.get(old.name)
        if new is None:
            diags.append(
                Diagnostic(
                    code=DiagnosticCode.CONTRACT_WEAKENED,
                    severity=DiagnosticSeverity.ERROR,
                    message=(
                        f"function '{before.function}': obligation '{old.name}' "
                        "was deleted from the contract"
                    ),
                    location=SourceLocation(function=before.function, line=0),
                    fixes=(
                        SuggestedFix(
                            description=f"restore obligation '{old.name}' "
                            "instead of deleting it",
                        ),
                    ),
                    metadata={"obligation": old.name, "kind": "deleted"},
                )
            )
        elif rank[new.state] < rank[old.state]:
            diags.append(
                Diagnostic(
                    code=DiagnosticCode.CONTRACT_WEAKENED,
                    severity=DiagnosticSeverity.ERROR,
                    message=(
                        f"function '{before.function}': obligation '{old.name}' "
                        f"weakened from {old.state.value} to {new.state.value}"
                    ),
                    location=SourceLocation(function=before.function, line=0),
                    fixes=(
                        SuggestedFix(
                            description=f"restore obligation '{old.name}' to "
                            f"{old.state.value}; do not relax the contract to "
                            "silence a diagnostic",
                        ),
                    ),
                    metadata={
                        "obligation": old.name,
                        "kind": "downgraded",
                        "from": old.state.value,
                        "to": new.state.value,
                    },
                )
            )
    return diags


@dataclass(frozen=True)
class ContractLedger:
    """Facade composing the three hardening capabilities onto the existing
    :class:`TrustChecker`."""

    strict: bool = True

    def reconcile(
        self,
        contract: ContractSource,
        verifier_environments: Mapping[str, str | None],
    ) -> LedgerResult:
        return reconcile(contract, verifier_environments)

    def check_vacuity(self, contract: ContractSource) -> list[Diagnostic]:
        return check_vacuity(contract)

    def detect_weakening(
        self, before: ContractSource, after: ContractSource
    ) -> list[Diagnostic]:
        return detect_weakening(before, after)

    def trust_check(self, contract: ContractSource) -> TrustCheckResult:
        return TrustChecker(strict=self.strict).check(contract)

    def check_all(
        self,
        contract: ContractSource,
        verifier_environments: Mapping[str, str | None],
        *,
        before: ContractSource | None = None,
    ) -> tuple[LedgerResult, list[Diagnostic]]:
        """Return the ledger and all diagnostics in one call (trust / vacuity /
        weakening, merged)."""
        diagnostics = list(self.trust_check(contract).diagnostics)
        diagnostics.extend(self.check_vacuity(contract))
        if before is not None:
            diagnostics.extend(self.detect_weakening(before, contract))
        return self.reconcile(contract, verifier_environments), diagnostics


__all__ = [
    "LedgerState",
    "ObligationLedgerEntry",
    "LedgerResult",
    "reconcile",
    "check_vacuity",
    "detect_weakening",
    "ContractLedger",
]
