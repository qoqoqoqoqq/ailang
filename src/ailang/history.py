"""P2-4 Semantic evolution history: record versions and rationale of design decisions.

Corresponds to the design document: semantic evolution history (derived
from ASE 2026 "stale comments mislead") -- let AI understand "why it was
designed this way" instead of only seeing the current state.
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
    """Record decision history per function, sorted by version, so AI can understand the rationale."""

    def __init__(self) -> None:
        self._records: list[DecisionRecord] = []

    def record(self, record: DecisionRecord) -> None:
        self._records.append(record)

    def for_function(self, function: str) -> list[DecisionRecord]:
        records = [r for r in self._records if r.function == function]
        return sorted(records, key=lambda r: r.version)
