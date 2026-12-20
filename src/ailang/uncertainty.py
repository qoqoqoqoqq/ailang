"""P1-1 Uncertainty quantification: three-state obligation + confidence + review queue.

Corresponds to the design document: uncertainty quantification (Quasar
conformal prediction) -- building on the P0-5 **three-state obligation
model**, attach uncertainty to "runtime check / assumed" obligations via
confidence; the review UI highlights only low-confidence or "assumed"
spots.

Integration with P0-5 (2026-12-19 revision): markers are no longer
free-floating and must be bound to an ``Obligation``; a "proved"
obligation must not carry an uncertainty marker.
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
    """An AI-declared uncertainty statement about an obligation.

    ``obligation`` must be ``RUNTIME_CHECK`` or ``ASSUMED`` -- a proved
    obligation has no uncertainty to speak of.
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
    """During human review, show only the key items instead of drowning reviewers in high-confidence content.

    Highlighting rules (based on the three states):
    - "Assumed" obligations are always highlighted regardless of confidence
      (they are the review focus within the three states);
    - Low-confidence "runtime check" obligations are highlighted;
    - High-confidence "runtime check" obligations are not highlighted.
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
