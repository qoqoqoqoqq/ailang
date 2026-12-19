"""P1-3 结构化查询接口：按依赖/effect 查询项目函数，探索可复现。

对应设计文档：结构化查询接口（AOCI）——AI 用结构化查询探索项目，
而非随意 grep，探索过程可复现。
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
    """项目函数语义索引，支持结构化查询。"""

    def __init__(self) -> None:
        self._records: list[FunctionRecord] = []

    def add(self, record: FunctionRecord) -> None:
        self._records.append(record)

    def query(self, query: Query) -> list[FunctionRecord]:
        """按查询条件过滤；保持插入顺序，保证结果可复现。"""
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
