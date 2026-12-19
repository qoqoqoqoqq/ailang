"""P2-1 任务条件化视图：按任务标签切片语义。

对应设计文档：任务条件化视图（Addy Osmani）——改前端时只加载相关语义，
不加载数据库迁移警告，解决静态文件无法按任务条件化。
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
    """按任务标签加载语义切片，保持插入顺序（可复现）。"""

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
