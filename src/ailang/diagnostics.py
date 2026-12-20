"""P0-1 machine-readable error protocol.

Turns compiler/verifier feedback into structured, serializable diagnostics
that AI can consume directly.
Corresponding design doc: machine-readable error protocol
(Rust diagnostics + Dafny verification feedback).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import json
from typing import Any, Iterable


class DiagnosticCode(str, Enum):
    """Stable machine-readable diagnostic codes."""

    SYNTAX_ERROR = "SYNTAX_ERROR"
    TYPE_ERROR = "TYPE_ERROR"
    CONTRACT_VIOLATION = "CONTRACT_VIOLATION"
    CONTRACT_UNTRUSTED = "CONTRACT_UNTRUSTED"
    CONTRACT_WEAKENED = "CONTRACT_WEAKENED"
    VACUOUS_CONTRACT = "VACUOUS_CONTRACT"
    EFFECT_VIOLATION = "EFFECT_VIOLATION"
    CONSISTENCY_DRIFT = "CONSISTENCY_DRIFT"
    QUERY_ERROR = "QUERY_ERROR"


class DiagnosticSeverity(str, Enum):
    """Severity. ERROR requires an AI fix; WARNING for human review; INFO is informational only."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True)
class SourceLocation:
    """Function name plus line/column within host source code."""

    function: str
    line: int
    column: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {"function": self.function, "line": self.line, "column": self.column}


@dataclass(frozen=True)
class SuggestedFix:
    """Fix suggestion for AI: natural-language description plus an optional patch snippet."""

    description: str
    patch: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"description": self.description, "patch": self.patch}


class MissingFixHint:
    """Hint object emitted when an ERROR diagnostic lacks a fix suggestion (acceptable in lenient mode)."""

    def __init__(self, text: str = "no automated fix available; human review required"):
        self.text = text

    def __repr__(self) -> str:
        return f"MissingFixHint({self.text!r})"


@dataclass(frozen=True)
class Diagnostic:
    """A single structured diagnostic."""

    code: DiagnosticCode
    severity: DiagnosticSeverity
    message: str
    location: SourceLocation
    fixes: tuple[SuggestedFix, ...] = field(default_factory=tuple)
    # Machine-readable extra fields (e.g. drift location: path / observed_hash / affected_functions).
    # Defaults to an empty dict so all existing construction sites stay unchanged and backward compatible.
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # Enum validation: ensure the value is a legitimate enum member (guards against forged code/severity).
        if not isinstance(self.code, DiagnosticCode):
            raise ValueError(f"invalid diagnostic code: {self.code!r}")
        if not isinstance(self.severity, DiagnosticSeverity):
            raise ValueError(f"invalid severity: {self.severity!r}")

    @property
    def needs_fix(self) -> bool:
        return self.severity == DiagnosticSeverity.ERROR and not self.fixes

    @property
    def fix_hint(self) -> MissingFixHint | None:
        return MissingFixHint() if self.needs_fix else None

    def to_dict(self) -> dict[str, Any]:
        result = {
            "code": self.code.value,
            "severity": self.severity.value,
            "message": self.message,
            "location": self.location.to_dict(),
            "fixes": [fix.to_dict() for fix in self.fixes],
        }
        if self.metadata:
            result["metadata"] = dict(self.metadata)
        return result

    def to_json(self, *, indent: int | None = None) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)


class DiagnosticStream:
    """A collection of diagnostics supporting gathering, filtering, and bulk serialization as AI repair-loop input."""

    def __init__(self, diagnostics: Iterable[Diagnostic] | None = None):
        self._items: list[Diagnostic] = list(diagnostics) if diagnostics else []

    def add(self, diagnostic: Diagnostic) -> None:
        self._items.append(diagnostic)

    def filter(self, *, severity: DiagnosticSeverity | None = None) -> list[Diagnostic]:
        if severity is None:
            return list(self._items)
        return [d for d in self._items if d.severity == severity]

    @property
    def count(self) -> int:
        return len(self._items)

    def to_dict(self) -> dict[str, Any]:
        return {
            "count": self.count,
            "diagnostics": [d.to_dict() for d in self._items],
        }

    def to_json(self, *, indent: int | None = None) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)
