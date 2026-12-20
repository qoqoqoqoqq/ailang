"""P2-1 Task-conditioned view: slice semantics by task tags.

Corresponds to the design document: task-conditioned view (Addy Osmani) --
when changing the frontend, load only relevant semantics and not database
migration warnings, solving the fact that static files cannot be
conditioned by task.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SemanticUnit:
    name: str
    tags: frozenset[str] = field(default_factory=frozenset)

    def __init__(self, name: str, tags: set[str] | frozenset[str]):
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "tags", frozenset(tags))


@dataclass(frozen=True)
class TaskContext:
    task: str
    tags: frozenset[str] = field(default_factory=frozenset)

    def __init__(self, task: str, tags: set[str] | frozenset[str]):
        object.__setattr__(self, "task", task)
        object.__setattr__(self, "tags", frozenset(tags))


class TaskView:
    """Load semantic slices by task tags, preserving insertion order (reproducible)."""

    def __init__(self, units: list[SemanticUnit]):
        self._units = list(units)

    def load(self, context: TaskContext) -> list[SemanticUnit]:
        if not context.tags:
            return []
        return [
            unit
            for unit in self._units
            if unit.tags & context.tags
        ]
