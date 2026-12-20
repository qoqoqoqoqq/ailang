"""P1-3 Structured query interface: query project functions by dependencies/effects, with reproducible exploration.

Corresponds to the design document: structured query interface (AOCI) --
AI explores the project with structured queries instead of ad-hoc grep,
and the exploration process is reproducible.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class QueryField(str, Enum):
    FUNCTION_NAME = "function_name"
    DEPENDENCIES = "dependencies"
    EFFECTS = "effects"


class QueryOperator(str, Enum):
    EQUALS = "equals"
    CONTAINS = "contains"


@dataclass(frozen=True)
class FunctionRecord:
    function_name: str
    dependencies: tuple[str, ...] = field(default_factory=tuple)
    effects: tuple[str, ...] = field(default_factory=tuple)

    def __init__(
        self,
        function_name: str,
        dependencies: list[str] | None = None,
        effects: list[str] | None = None,
    ):
        object.__setattr__(self, "function_name", function_name)
        object.__setattr__(self, "dependencies", tuple(dependencies or []))
        object.__setattr__(self, "effects", tuple(effects or []))


@dataclass(frozen=True)
class Query:
    field: QueryField
    op: QueryOperator
    value: str


class ProjectIndex:
    """Semantic index of project functions, supporting structured queries."""

    def __init__(self) -> None:
        self._records: list[FunctionRecord] = []

    def add(self, record: FunctionRecord) -> None:
        self._records.append(record)

    def query(self, query: Query) -> list[FunctionRecord]:
        """Filter by query criteria; insertion order is preserved to keep results reproducible."""
        matches: list[FunctionRecord] = []

        for record in self._records:
            if query.field == QueryField.FUNCTION_NAME:
                field_value = record.function_name
            elif query.field == QueryField.DEPENDENCIES:
                field_value = record.dependencies
            elif query.field == QueryField.EFFECTS:
                field_value = record.effects
            else:
                continue

            if self._matches(field_value, query.op, query.value):
                matches.append(record)

        return matches

    @staticmethod
    def _matches(field_value: object, op: QueryOperator, value: str) -> bool:
        if op == QueryOperator.EQUALS:
            return field_value == value
        if op == QueryOperator.CONTAINS:
            if isinstance(field_value, (list, tuple)):
                return value in field_value
            return value in str(field_value)
        return False
